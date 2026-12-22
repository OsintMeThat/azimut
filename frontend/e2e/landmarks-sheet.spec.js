import { test, expect } from '@playwright/test';
import { awaitMapReady, installAppFixture } from './app.fixture.js';

/**
 * The sheet Landmarks draws on (`tools/landmarks/Plan.svelte`), with a real pointer: the ground a photo
 * shows, drawn as seen from above. Only a browser lays the sheet out, so only here does a stroke end where
 * the hand left it.
 */

/** One stroke of the pointer, in the sheet's own pixels. */
async function stroke(page, from, to) {
  await page.mouse.move(...from);
  await page.mouse.down();
  await page.mouse.move(...to, { steps: 20 });
  await page.mouse.up();
}

test('a road drawn on the sheet is a thing in the list with its distance, and Ctrl+Z takes it back', async ({ page }) => {
  await page.setViewportSize({ width: 1500, height: 900 });
  await installAppFixture(page);
  await page.route('**/api/cases/*/landmarks', (route) => route.fulfill({ json: [] }));
  const searched = [];
  await page.route('**/api/landmarks/plan', (route) => { searched.push(route.request().url()); return route.fulfill({ json: {} }); });
  await page.goto('/#landmarks');
  await awaitMapReady(page);

  const sheet = page.locator('.lm-plan-field');
  const box = await sheet.boundingBox();
  const mid = box.x + box.width / 2;
  // Line is the tool out on an empty sheet: a press on it would put it away
  await expect(page.getByRole('button', { name: /^Line/ }).first()).toHaveAttribute('aria-pressed', 'true');
  // well ahead of the camera, from left to right
  await stroke(page, [mid - 90, box.y + box.height * 0.35], [mid + 90, box.y + box.height * 0.35]);

  const rows = page.locator('.lm-clue');
  await expect(rows).toHaveCount(1);
  await expect(rows.first()).toContainText('Road');
  await expect(rows.first()).toContainText(/≈ \d+ m/);
  // a plan is searched on the press of Search, never by itself
  expect(searched).toEqual([]);

  await page.keyboard.press('Control+z');
  await expect(rows).toHaveCount(0);
});
