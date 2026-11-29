import { test, expect } from '@playwright/test';
import { CASE_ID, awaitMapReady, installAppFixture, showSaved } from './app.fixture.js';

// Opening a second case must not leave the first one's rows on screen while the
// new index is still on its way — the panel would be reading one case under the
// name of another.

const point = {
  lat: 48.8584,
  lon: 2.2945,
  geo: { state: 'ok', country_code: 'fr', country: 'France' },
  continent: 'Europe',
  country_en: 'France',
};

test('clears capture rows before a different case index arrives', async ({ page }) => {
  const secondId = 'browser-test-b';
  const fixture = await installAppFixture(page, {
    cases: [
      { id: CASE_ID, name: 'Case A', scratch: false, folders: [] },
      { id: secondId, name: 'Case B', scratch: false, folders: [] },
    ],
    // a capture is listed and never drawn on a map, so each case has a place the map draws
    savedIndexes: {
      [CASE_ID]: [
        { id: 'capture-a', key: 'capture-a', kind: 'capture', title: 'Capture A', ...point },
        { id: 'place-a', key: 'place-a', kind: 'place', title: 'Place A', ...point },
      ],
      [secondId]: [
        { id: 'capture-b', key: 'capture-b', kind: 'capture', title: 'Capture B', ...point },
        { id: 'place-b', key: 'place-b', kind: 'place', title: 'Place B', ...point },
      ],
    },
    savedIndexDelays: { [secondId]: 1200 },
  });

  await page.goto('/#satellite');
  await awaitMapReady(page); // the rows are read beside a map, and one mark is on it
  const savedPanel = page.locator('.captures');
  await showSaved(page, 'Captures');
  await expect(savedPanel.getByText('Capture A', { exact: true })).toBeVisible();
  await expect(page.locator('.saved-place-drop')).toHaveCount(1);
  await expect(page.locator('.saved-mark-capture')).toHaveCount(0);
  await page.getByTitle('Switch case').click();
  await page.locator('.menu .item').filter({ hasText: 'Case B' }).click();

  await expect(savedPanel.getByText('Capture A', { exact: true })).toBeHidden({ timeout: 500 });
  await expect(page.locator('.saved-place-drop')).toBeHidden({ timeout: 500 });
  await expect(savedPanel.getByText('Capture B', { exact: true })).toBeVisible();
  await expect(page.locator('.saved-place-drop')).toHaveCount(1);
  fixture.expectNoUnexpectedRequests();
});
