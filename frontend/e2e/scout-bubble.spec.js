/**
 * Scout's bubble before Scout is installed: over the tools, in reach, one press from the
 * plugin, and out of the way for good when it is hidden.
 */
import { expect, test } from '@playwright/test';
import { installAppFixture } from './app.fixture.js';

const scout = { id: 'scout', name: 'Scout', version: '0.16.0+public', api: 1, description: '', source: 'folder',
  enabled: true, loaded: true, error: null, restart: false, status: null, ui: null };
const bubble = (page) => page.getByRole('button', { name: 'Scout, the assistant', exact: true });
const card = (page) => page.getByRole('dialog', { name: 'Scout', exact: true });

test('a press on it says what Scout is, and Install puts it there', async ({ page }) => {
  await installAppFixture(page, { settings: { scout_bubble: true } });
  const asked = [];
  let ready;
  const held = new Promise((resolve) => { ready = resolve; });
  await page.route('**/api/plugins/scout/download', async (route) => {
    asked.push(route.request().method());
    await held;
    return route.fulfill({ json: { api_versions: [1], plugins: [scout], installed: 'scout' } });
  });
  await page.goto('/#notebook');
  await expect(bubble(page)).toBeVisible();
  const at = await bubble(page).boundingBox();
  const view = page.viewportSize();
  expect(view.width - at.x - at.width).toBeCloseTo(20, 0);
  expect(view.height - at.y - at.height).toBeCloseTo(20, 0);
  await bubble(page).click();
  await expect(card(page)).toBeVisible();
  const box = await card(page).boundingBox();
  expect(box.y).toBeGreaterThan(0);
  expect(box.y + box.height).toBeLessThan(at.y);
  expect(box.x + box.width).toBeLessThanOrEqual(view.width);
  await page.screenshot({ path: test.info().outputPath('scout-card.png') });
  expect(asked).toEqual([]);
  await card(page).getByRole('button', { name: 'Install Scout', exact: true }).click();
  await expect(card(page).getByRole('button', { name: 'Installing…', exact: true })).toBeDisabled();
  ready();
  await expect(bubble(page)).toHaveCount(0);
  expect(asked).toEqual(['POST']);
  await expect(page.getByText('Scout is on: press it to choose Claude or ChatGPT')).toBeVisible();
});

test('it is dragged to the other side, stays there, and Hide takes it off until Settings brings it back', async ({ page }) => {
  await installAppFixture(page, { settings: { scout_bubble: true } });
  await page.goto('/#notebook');
  const at = await bubble(page).boundingBox();
  await page.mouse.move(at.x + 28, at.y + 28);
  await page.mouse.down();
  await page.mouse.move(300, 300, { steps: 6 });
  await page.mouse.up();
  await expect.poll(async () => (await bubble(page).boundingBox()).x).toBeCloseTo(20, 0);
  await expect(card(page)).toHaveCount(0);
  await page.reload();
  await expect.poll(async () => (await bubble(page).boundingBox()).x).toBeCloseTo(20, 0);
  await bubble(page).click();
  await card(page).getByRole('button', { name: 'Hide this bubble', exact: true }).click();
  await expect(bubble(page)).toHaveCount(0);
  await page.reload();
  await expect(page.getByRole('button', { name: 'Settings', exact: true })).toBeVisible();
  await expect(bubble(page)).toHaveCount(0);
  await page.getByRole('button', { name: 'Settings', exact: true }).click();
  await page.getByRole('button', { name: 'Plugins', exact: true }).click();
  await page.getByRole('checkbox', { name: "Show Scout's bubble", exact: true }).check();
  await expect(bubble(page)).toBeVisible();
});
