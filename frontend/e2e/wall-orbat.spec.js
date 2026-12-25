import { expect, test } from '@playwright/test';
import { CASE_ID } from './app.fixture.js';
import { installWallFixture } from './wall.fixture.js';

/**
 * An order of battle and a family built from nothing, moved through the days and found again.
 * Only a browser lays the cards out and carries one onto another, so only here is a unit seen
 * to change command.
 */
const card = (page, name) => page.locator('[data-card]').filter({ hasText: name });
const box = async (page, name) => card(page, name).boundingBox();
const spec = (held) => [...held.walls.values()][0]?.spec;

/** The case, whose scene also brings what stands under a force and the kin of whoever starts a family. */
async function install(page) {
  const held = await installWallFixture(page);
  await page.route(`**/api/cases/${CASE_ID}/walls/scene`, (route) => {
    const body = route.request().postDataJSON();
    const ties = [...held.links, ...held.statements.map((claim) => ({ type: claim.states, from: claim.about, to: claim.joins }))];
    const members = new Set([...body.members, ...body.roots, ...body.family]);
    for (let before = -1; before !== members.size;) {
      before = members.size;
      for (const { type, from, to } of ties) {
        if (type === 'part-of' && members.has(to)) members.add(from);
        if ((type === 'parent-of' || type === 'partner-of') && (members.has(from) || members.has(to))) members.add(from).add(to);
      }
    }
    return route.fallback({ postData: JSON.stringify({ ...body, members: [...members].filter(Boolean) }) });
  });
  await page.setViewportSize({ width: 1366, height: 768 });
  await page.goto('/#wall');
  return held;
}
/** Type names one after the other in the box that adds, and close it. */
async function type(page, label, names) {
  const field = page.getByRole('searchbox', { name: label });
  await expect(field).toBeFocused();
  for (const name of names) {
    await field.fill(name);
    await field.press('Enter');
    await expect(card(page, name)).toBeVisible();
    if (name !== names.at(-1)) await expect(field).toHaveValue('');
  }
  if (await field.count()) await field.press('Escape');
}
/** The first force or the first person: the wall asks for it, with the hand already in the field. */
async function begin(page, label, name) {
  const field = page.getByRole('searchbox', { name: label });
  await expect(field).toBeFocused();
  await field.fill(name);
  await field.press('Enter');
}
const add = async (page, what, name) => {
  await card(page, name).hover();
  await page.getByRole('button', { name: `${what}: ${name}` }).click();
};
/** Whether a unit is drawn in the column of one command rather than the other. */
const stands = (page, unit, under, notUnder) => expect.poll(async () => {
  const [own, yes, no] = [await box(page, unit), await box(page, under), await box(page, notUnder)];
  return Boolean(own && yes && no) && Math.abs(own.x - yes.x) < Math.abs(own.x - no.x);
}).toBe(true);

test('a small brigade is built, a battalion changes command on a day, and the wall comes back as it was left', async ({ page }) => {
  test.setTimeout(60_000);
  const held = await install(page);
  await page.getByRole('button', { name: /Order of battle/ }).click();
  await begin(page, 'Add a unit', 'Orsenian Army');
  await page.getByRole('button', { name: 'Add its first unit' }).click();
  await type(page, 'Under Orsenian Army', ['41st Brigade', '12th Brigade']);
  await add(page, 'Add a unit under it', '41st Brigade');
  await type(page, 'Under 41st Brigade', ['1st Battalion', '2nd Battalion']);
  // the box shut, the keyboard is on the wall again
  await expect(page.locator('[data-card]:focus')).toContainText('41st Brigade');
  expect([...held.entities.values()].map((unit) => unit.attrs.echelon ?? null)).toEqual(['army', 'brigade', 'brigade', 'battalion', 'battalion']);
  await stands(page, '2nd Battalion', '41st Brigade', '12th Brigade');
  // nothing is dated yet, so there is no day to read
  await expect(page.getByRole('slider', { name: 'Day', exact: true })).toHaveCount(0);

  // carried onto the other brigade: it asks since when, and fills nothing in
  const [from, to] = [await box(page, '2nd Battalion'), await box(page, '12th Brigade')];
  await page.mouse.move(from.x + 80, from.y + 20);
  await page.mouse.down();
  await page.mouse.move(to.x + 20, to.y + 30, { steps: 6 });
  await page.mouse.move(to.x + 90, to.y + 40, { steps: 3 });
  await expect(page.getByText('Under 12th Brigade')).toBeVisible();
  await page.mouse.up();
  const since = page.getByRole('dialog', { name: 'Since when' });
  await expect(since.getByLabel('Since when')).toHaveValue('');
  // the hand is already in the date: typed at once, a "/" is a "/" and not the wall's search
  await expect(since.getByLabel('Since when')).toBeFocused();
  await page.keyboard.type('14/03/2026');
  await page.keyboard.press('Enter');
  await expect(since).toHaveCount(0);
  await stands(page, '2nd Battalion', '12th Brigade', '41st Brigade');
  await expect.poll(() => held.statements).toMatchObject([{ states: 'part-of', when: { start: '2026-03-14' } }]);

  // the days turn it back, and forward
  const day = page.getByRole('slider', { name: 'Day', exact: true });
  const typed = page.getByRole('textbox', { name: 'Day the wall is read at' });
  await typed.fill('10/03/2026');
  await typed.press('Enter');
  await stands(page, '2nd Battalion', '41st Brigade', '12th Brigade');
  await page.getByRole('button', { name: 'The change after' }).click();
  await expect(day).toHaveAttribute('aria-valuetext', '14 Mar 2026. 2nd Battalion is part of 12th Brigade');
  await stands(page, '2nd Battalion', '12th Brigade', '41st Brigade');

  // a year is read at its end, and the foot says the wall is not read today
  await typed.fill('2025');
  await expect(page.getByText('At the end of 2025')).toBeVisible();
  await stands(page, '2nd Battalion', '41st Brigade', '12th Brigade');
  const back = page.getByRole('region', { name: 'Days' }).getByRole('button', { name: 'Back to today' });
  await back.click();
  await stands(page, '2nd Battalion', '12th Brigade', '41st Brigade');
  await expect(back).toBeHidden();
  await typed.fill('14/03/2026');

  // folded, saved, and the same after the page is opened again
  await card(page, '41st Brigade').hover();
  await page.getByRole('button', { name: 'Fold 41st Brigade' }).click();
  await expect(card(page, '1st Battalion')).toHaveCount(0);
  await expect(page.getByRole('button', { name: 'Unfold 41st Brigade' })).toHaveText('1');
  await expect.poll(() => [Object.values(spec(held).orbat.folds), spec(held).day]).toEqual([[true], '2026-03-14']);
  await page.reload();
  await expect(card(page, '2nd Battalion')).toBeVisible();
  await expect(card(page, '1st Battalion')).toHaveCount(0);
  await stands(page, '2nd Battalion', '12th Brigade', '41st Brigade');
  await expect(day).toHaveAttribute('aria-valuetext', /14 Mar 2026/);
  await page.getByRole('button', { name: 'Unfold 41st Brigade' }).click();
  await expect(card(page, '1st Battalion')).toBeVisible();
});

test('names typed without a pause are each filed whole, in the first box and under a unit', async ({ page }) => {
  const held = await install(page);
  await page.route(`**/api/cases/${CASE_ID}/entities`, async (route) => {
    await new Promise((done) => setTimeout(done, 300));
    await route.fallback();
  });
  const typed = async (names) => {
    for (const name of names) {
      await page.keyboard.type(name, { delay: 20 });
      await page.keyboard.press('Enter');
    }
  };
  const labels = () => [...held.entities.values()].map((unit) => unit.label);
  await page.getByRole('button', { name: /Order of battle/ }).click();
  await expect(page.getByRole('searchbox', { name: 'Add a unit' })).toBeFocused();
  await typed(['Orsenian Army', 'Kolm Guard']);
  await expect.poll(labels).toEqual(['Orsenian Army', 'Kolm Guard']);
  // both are drawn, and the hand is still in the field for the next one
  await typed(['Tarsk Corps']);
  await expect.poll(labels).toEqual(['Orsenian Army', 'Kolm Guard', 'Tarsk Corps']);
  await expect(page.getByRole('searchbox', { name: 'Add a unit' })).toHaveCount(0);
  await page.getByRole('button', { name: 'Add its first unit' }).first().click();
  const field = page.getByRole('searchbox', { name: 'Under Orsenian Army' });
  await expect(field).toBeFocused();
  await typed(['Alfa Company', 'Bravo Company', 'Charlie Company']);
  await expect(field).toHaveValue('');
  await expect(card(page, 'Charlie Company')).toBeVisible();
  expect(labels().slice(3)).toEqual(['Alfa Company', 'Bravo Company', 'Charlie Company']);
  await expect(page.locator('[data-card]')).toHaveCount(3);
});

test('a brigade pasted with its indents is shown as it is read, filed in one go and taken back in one', async ({ page }) => {
  const held = await install(page);
  await page.getByRole('button', { name: /Order of battle/ }).click();
  await expect(page.getByRole('searchbox', { name: 'Add a unit' })).toBeFocused();
  await page.getByRole('searchbox', { name: 'Add a unit' }).evaluate((field, text) => {
    const data = new DataTransfer();
    data.setData('text/plain', text);
    field.dispatchEvent(Object.assign(new Event('paste', { bubbles: true, cancelable: true }), { clipboardData: data }));
  }, '41st Brigade\n\t1st Battalion\n\t\tA Company\n\t2nd Battalion\n\t\tA Company');
  await expect(page.getByRole('list', { name: 'As it is read' }).getByRole('listitem')).toHaveText(['41st Brigade', '1st Battalion', 'A Company', '2nd Battalion', 'A Company']);
  expect(held.entities.size).toBe(0);
  await expect(page.getByRole('button', { name: 'Add 5 units' })).toBeFocused();
  await page.keyboard.press('Enter');
  await expect(card(page, 'A Company')).toHaveCount(2);
  await expect(page.getByRole('region', { name: '41st Brigade' })).toBeVisible();
  const [battalion, company] = [await box(page, '1st Battalion'), await card(page, 'A Company').first().boundingBox()];
  expect(company.y).toBeGreaterThan(battalion.y);
  await expect.poll(() => held.links.filter((link) => link.type === 'part-of')).toHaveLength(4);

  await page.locator('[data-card]').first().focus();
  await page.keyboard.press('Control+z');
  await expect(page.getByText('Which force is this about?')).toBeVisible();
});

test('a family of three generations is built from one name, and folded from the keyboard', async ({ page }) => {
  const held = await install(page);
  await page.getByRole('button', { name: /Family tree/ }).click();
  await begin(page, 'Add somebody', 'Josse Falk');
  await add(page, 'Add a partner', 'Josse Falk');
  await type(page, 'A partner of Josse Falk', ['Hedda Falk']);
  await add(page, 'Add a child', 'Hedda Falk');
  await expect(page.getByRole('radio', { name: 'With Josse Falk' })).toBeChecked();
  await type(page, 'A child of Hedda Falk', ['Edric Falk', 'Tilda Falk']);
  await add(page, 'Add a child', 'Edric Falk');
  await type(page, 'A child of Edric Falk', ['Ilse Falk']);

  await expect.poll(async () => {
    const [josse, hedda, edric, tilda, ilse] = await Promise.all(['Josse', 'Hedda', 'Edric', 'Tilda', 'Ilse'].map(async (name) => Math.round((await box(page, `${name} Falk`)).y)));
    return [josse === hedda, edric === tilda, josse < edric, edric < ilse];
  }).toEqual([true, true, true, true]);
  await expect.poll(() => held.links.filter((link) => link.type === 'parent-of')).toHaveLength(5);
  // the parent nobody named is asked for, not made up
  await expect(page.getByRole('button', { name: 'Add the other parent of Ilse Falk' })).toBeVisible();

  await card(page, 'Edric Falk').focus();
  await page.keyboard.press(' ');
  await expect(card(page, 'Ilse Falk')).toHaveCount(0);
  await expect(page.getByRole('button', { name: 'Unfold Edric Falk' })).toHaveText('1');
  await page.keyboard.press('ArrowUp');
  await expect(page.locator('[data-card]:focus')).toContainText(/Josse|Hedda/);
  await expect.poll(() => Object.values(spec(held)?.family.folds ?? {})).toEqual([true]);
  await page.reload();
  await expect(card(page, 'Tilda Falk')).toBeVisible();
  await expect(card(page, 'Ilse Falk')).toHaveCount(0);
});
