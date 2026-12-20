import { expect, test } from '@playwright/test';
import { installAppFixture, openProofWithPanel, showProofTab } from './app.fixture.js';

/**
 * Watermarks over a proof, end to end in Geo Proof's Style tab: one repeated across
 * the page that no press lands on, one laid once and dragged into place, as many as
 * asked, and the save carrying them.
 */
const watermarkNodes = (page) => page.evaluate(() => window.Konva.stages[0]
  .find((node) => node.id().startsWith('wm-'))
  .map((node) => ({ id: node.id(), kind: node.getClassName(), listening: node.listening(), x: node.x(), y: node.y() })));

/** Where a node's centre is on the screen. */
const onScreen = (page, id) => page.evaluate((nodeId) => {
  const stage = window.Konva.stages[0];
  const rect = stage.findOne(`#${nodeId}`).getClientRect();
  const box = stage.container().getBoundingClientRect();
  return { x: box.left + rect.x + rect.width / 2, y: box.top + rect.y + rect.height / 2 };
}, id);

test('watermarks are added as many as asked, repeated or laid once, and saved with the proof', async ({ page }) => {
  const fixture = await installAppFixture(page);
  await openProofWithPanel(page);
  await showProofTab(page, 'Style');

  const list = page.locator('.wml');
  await list.getByRole('button', { name: 'Add watermark' }).click();
  await expect(list.locator('.wml-item')).toHaveCount(1);
  await expect.poll(() => watermarkNodes(page)).toEqual([expect.objectContaining({ kind: 'Shape', listening: false })]);

  // laid once, it is words with their centre in the middle of the page, dragged elsewhere
  await list.getByRole('radio', { name: 'Once' }).click();
  await expect(list).toContainText('Drag it on the proof to place it.');
  await expect.poll(async () => (await watermarkNodes(page))[0]?.kind).toBe('Text');
  const [once] = await watermarkNodes(page);
  const from = await onScreen(page, once.id);
  await page.mouse.move(from.x, from.y);
  await page.mouse.down();
  await page.mouse.move(from.x - 60, from.y - 40, { steps: 8 });
  await page.mouse.up();
  await expect.poll(async () => (await watermarkNodes(page))[0].x).toBeLessThan(once.x - 20);

  // a second one, its own row and its own node, then the first taken off
  await list.getByRole('button', { name: 'Add watermark' }).click();
  await expect(list.locator('.wml-item')).toHaveCount(2);
  await expect.poll(async () => (await watermarkNodes(page)).length).toBe(2);
  await list.locator('.wml-item').nth(1).locator('input[type="text"]').fill('INTERNAL');

  await page.getByRole('button', { name: 'Save proof', exact: true }).click();
  await expect.poll(() => fixture.proofSaves.length).toBe(1);
  const saved = fixture.proofSaves[0].spec.watermarks;
  expect(saved).toHaveLength(2);
  expect(saved[0]).toMatchObject({ kind: 'text', tile: false });
  expect(saved[0].x).toBeLessThan(0.5);
  expect(saved[0].y).toBeLessThan(0.5);
  expect(saved[1]).toMatchObject({ kind: 'text', text: 'INTERNAL', tile: true });

  await list.locator('.wml-item').first().getByRole('button', { name: 'Remove watermark' }).click();
  await expect(list.locator('.wml-item')).toHaveCount(1);
  await expect.poll(async () => (await watermarkNodes(page)).length).toBe(1);
});
