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
/** The box that creates, and its name: a wall has one open at a time. */
const nameField = (page) => page.getByRole('textbox', { name: 'Name', exact: true });
/** Type names one after the other in the box, which says where they go, and close it. */
async function type(page, where, names) {
  const field = nameField(page);
  await expect(field).toBeFocused();
  await expect(page.locator('.make .where')).toContainText(where);
  for (const name of names) {
    await field.fill(name);
    await field.press('Enter');
    await expect(card(page, name)).toBeVisible();
    if (name !== names.at(-1)) await expect(field).toHaveValue('');
  }
  if (await field.count()) await field.press('Escape');
}
/** The first force or the first person: an empty wall offers to create it. */
async function begin(page, press, name) {
  await page.getByRole('button', { name: press, exact: true }).click();
  await expect(nameField(page)).toBeFocused();
  await nameField(page).fill(name);
  await nameField(page).press('Enter');
}
/** Press something and carry it onto another, by the middle of each. */
async function carry(page, from, to) {
  const [a, b] = [await from.boundingBox(), await to.boundingBox()];
  await page.mouse.move(a.x + a.width / 2, a.y + a.height / 2);
  await page.mouse.down();
  await page.mouse.move(b.x + b.width / 2 - 60, b.y + b.height / 2, { steps: 6 });
  await page.mouse.move(b.x + b.width / 2, b.y + b.height / 2, { steps: 3 });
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
  await begin(page, 'Create a force', 'Orsenian Army');
  // what is typed next goes in it
  await expect(page.getByText('Now its units.')).toBeVisible();
  await type(page, 'Orsenian Army', ['41st Brigade', '12th Brigade']);
  await add(page, 'Add a unit under it', '41st Brigade');
  await type(page, '41st Brigade', ['1st Battalion', '2nd Battalion']);
  // the box shut, the keyboard is on the wall again
  await expect(page.locator('[data-card]:focus')).toContainText('41st Brigade');
  expect([...held.entities.values()].map((unit) => unit.attrs.echelon ?? null)).toEqual(['army', 'brigade', 'brigade', 'battalion', 'battalion']);
  await stands(page, '2nd Battalion', '41st Brigade', '12th Brigade');
  // nothing is dated yet, so there is no day to read
  await expect(page.getByRole('slider', { name: 'Day', exact: true })).toHaveCount(0);

  // carried onto the other brigade: it goes there at once, and is offered its date
  await carry(page, card(page, '2nd Battalion'), card(page, '12th Brigade'));
  await expect(page.getByText('Under 12th Brigade')).toBeVisible();
  await page.mouse.up();
  await stands(page, '2nd Battalion', '12th Brigade', '41st Brigade');
  expect(held.statements).toEqual([]);
  await page.getByRole('button', { name: 'Since when?' }).click();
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

test('names typed without a pause are each filed whole: a force, then what is in it', async ({ page }) => {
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
  await page.getByRole('button', { name: 'Create a force' }).click();
  await expect(nameField(page)).toBeFocused();
  await typed(['Orsenian Army', 'Alfa Company', 'Bravo Company', 'Charlie Company']);
  await expect(nameField(page)).toHaveValue('');
  await expect(card(page, 'Charlie Company')).toBeVisible();
  expect(labels()).toEqual(['Orsenian Army', 'Alfa Company', 'Bravo Company', 'Charlie Company']);
  await expect.poll(() => held.links.filter((link) => link.type === 'part-of')).toHaveLength(3);
  // another force has its own button
  await page.getByRole('toolbar', { name: 'Put on the wall' }).getByRole('button', { name: 'Force' }).click();
  await page.getByRole('radio', { name: 'Hostile' }).click();
  await nameField(page).fill('Kolm Guard');
  await nameField(page).press('Enter');
  await expect(page.getByRole('region', { name: 'Kolm Guard' })).toBeVisible();
  await expect.poll(() => [spec(held).orbat.roots.length, Object.values(spec(held).orbat.sides).at(-1)]).toEqual([2, 'hostile']);
});

test('the wall is made with the mouse: a unit from the bar, a note on it, and a crest dropped on its force', async ({ page }) => {
  const held = await install(page);
  await page.getByRole('button', { name: /Order of battle/ }).click();
  await begin(page, 'Create a force', 'Orsenian Army');
  await type(page, 'Orsenian Army', ['41st Brigade', '12th Brigade']);
  const bar = page.getByRole('toolbar', { name: 'Put on the wall' });
  await carry(page, bar.getByRole('button', { name: 'Unit' }), card(page, '12th Brigade'));
  await expect(page.getByText('Under 12th Brigade')).toBeVisible();
  await page.mouse.up();
  await type(page, '12th Brigade', ['3rd Tank Battalion']);
  expect([...held.entities.values()].at(-1).attrs).toMatchObject({ arm: 'armour', echelon: 'battalion' });

  await carry(page, bar.getByRole('button', { name: 'Note' }), card(page, '3rd Tank Battalion'));
  await expect(page.getByText('About 3rd Tank Battalion')).toBeVisible();
  await page.mouse.up();
  await page.keyboard.type('Seen twice at the bridge');
  await page.mouse.click(1300, 420);
  const note = page.getByRole('button', { name: 'Note: Seen twice at the bridge' });
  await expect(note).toBeVisible();
  const unit = [...held.entities.values()].at(-1).id;
  await expect.poll(() => spec(held).orbat.notes.map(({ text, on }) => [text, on])).toEqual([['Seen twice at the bridge', unit]]);
  // it takes its room: nothing is under it
  const [paper, tank] = [await note.boundingBox(), await box(page, '3rd Tank Battalion')];
  expect(paper.y).toBeGreaterThanOrEqual(tank.y + tank.height - 1);

  const posted = page.waitForRequest((request) => request.method() === 'POST' && request.url().includes('/images'));
  await page.route(`**/api/cases/${CASE_ID}/entities/*/images**`, (route) => route.fulfill({ json: { images: route.request().method() === 'POST' ? [{ id: 'crest', primary: true }] : [] } }));
  const head = await page.getByRole('region', { name: 'Orsenian Army' }).boundingBox();
  await page.getByRole('application', { name: 'Order of battle' }).evaluate((wall, [x, y]) => {
    const data = new DataTransfer();
    data.items.add(new File([new Uint8Array([137, 80, 78, 71])], 'eagle.png', { type: 'image/png' }));
    for (const kind of ['dragover', 'drop']) wall.dispatchEvent(new DragEvent(kind, { bubbles: true, cancelable: true, clientX: x, clientY: y, dataTransfer: data }));
  }, [head.x + 60, head.y + 20]);
  expect((await posted).url()).toContain(spec(held).orbat.roots[0]);
});

test('a brigade pasted with its indents is shown as it is read, filed in one go and taken back in one', async ({ page }) => {
  const held = await install(page);
  await page.getByRole('button', { name: /Order of battle/ }).click();
  await page.getByRole('button', { name: 'Create a force' }).click();
  await nameField(page).evaluate((field, text) => {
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

  await page.keyboard.press('Escape');
  await expect(nameField(page)).toHaveCount(0);
  await page.locator('[data-card]').first().focus();
  await page.keyboard.press('Control+z');
  await expect(page.getByText('Which force is this about?')).toBeVisible();
});

test('a family of three generations is built from one name, and folded from the keyboard', async ({ page }) => {
  const held = await install(page);
  await page.getByRole('button', { name: /Family tree/ }).click();
  await begin(page, 'Create a person', 'Josse Falk');
  await add(page, 'Add a partner', 'Josse Falk');
  await type(page, 'Josse Falk', ['Hedda Falk']);
  await add(page, 'Add a child', 'Hedda Falk');
  await expect(page.getByRole('radio', { name: 'With Josse Falk' })).toBeChecked();
  await type(page, 'Hedda Falk', ['Edric Falk', 'Tilda Falk']);
  await add(page, 'Add a child', 'Edric Falk');
  await type(page, 'Edric Falk', ['Ilse Falk']);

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
