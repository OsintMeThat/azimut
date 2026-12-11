import { test, expect } from '@playwright/test';
import { awaitMapReady, installAppFixture } from './app.fixture.js';

/**
 * The Layers menu the map tabs share (`components/LayerMenu.svelte`), on a real page.
 *
 * Only a browser lays it out: whether it opens whole, reaching no lower than the window or the map that
 * cuts it off, so its last rows can be scrolled to. Landmarks once nested Horizon's panel in a box of no
 * size, which shrank it to a strip; Detect's ran past a short window's edge.
 */

/** The open menu's last rows brought into view by its own scroll, inside what clips it. */
async function expectWhole(page, menu, clip) {
  await expect(menu).toBeVisible();
  const box = await menu.boundingBox();
  const edge = clip ? (await clip.boundingBox()).y + (await clip.boundingBox()).height : page.viewportSize().height;
  expect(box.height).toBeGreaterThan(200);
  expect(box.y + box.height).toBeLessThanOrEqual(edge);
  await menu.evaluate((node) => node.scrollTo(0, node.scrollHeight));
  await expect(menu.getByRole('button', { name: /in Satellite$/ })).toBeInViewport();
}

test('Landmarks offers the imagery and the layers every map tab does, its menu whole inside the map', async ({ page }) => {
  await page.setViewportSize({ width: 1024, height: 700 });
  await installAppFixture(page);
  await page.route('**/api/cases/*/landmarks', (route) => route.fulfill({ json: [] }));
  await page.goto('/#landmarks');
  await awaitMapReady(page);

  const corner = page.locator('.lm-controls');
  await corner.getByRole('button', { name: 'Imagery provider' }).click();
  await expect(corner.getByRole('option', { name: /Esri World Imagery/ })).toHaveAttribute('aria-selected', 'true');
  await corner.getByRole('button', { name: 'Imagery provider' }).click();

  await corner.getByRole('button', { name: /^Layers/ }).click();
  const menu = corner.getByRole('dialog', { name: 'Layers' });
  for (const heading of ['Reference', 'Events', 'Case', 'My layers', 'Added layers']) {
    await expect(menu.getByRole('button', { name: new RegExp(`^${heading}`) })).toBeVisible();
  }
  await expectWhole(page, menu, page.locator('.lm-col.map > .lm'));
  // the names read as words: the area's corner dots once painted every span of the corner orange
  const fills = await page.locator('.lm-controls .name').evaluateAll((names) => names.map((name) => getComputedStyle(name).backgroundColor));
  expect(fills.length).toBeGreaterThan(5);
  expect(fills.every((fill) => fill === 'rgba(0, 0, 0, 0)')).toBe(true);
  // the place search keeps its own room: the corner sits beside it or under it, never over it
  const search = await page.locator('.lm-col.map .map-search').boundingBox();
  const choices = await page.locator('.lm-choices').boundingBox();
  const apart = choices.y >= search.y + search.height || choices.x >= search.x + search.width;
  expect(apart).toBe(true);
});

test('Detect’s Layers menu stops at a short window’s edge, its last rows within reach', async ({ page }) => {
  await page.setViewportSize({ width: 1024, height: 600 });
  await installAppFixture(page);
  await page.goto('/#detect');
  await awaitMapReady(page);
  await page.locator('.map-choices').getByRole('button', { name: /^Layers/ }).click();
  await expectWhole(page, page.locator('.map-choices').getByRole('dialog', { name: 'Layers' }));
});
