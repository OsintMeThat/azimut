import { readFileSync } from 'node:fs';
import { createRequire } from 'node:module';
import { expect, test } from '@playwright/test';
import { installAppFixture, openProofWithPanel, showProofTab } from './app.fixture.js';

/**
 * The analyst's own fonts: a font imported in Settings › Fonts is listed in Geo Proof's
 * font menu under Your fonts, sets the proof's words, and is saved by its family's id.
 *
 * The server is the fixture's. The face it serves is a shipped one (Inter's Latin
 * regular, from the build's own packages), so the page registers and loads a real font
 * and no font file is committed for the test.
 */

const FACE = readFileSync(createRequire(import.meta.url).resolve('@fontsource/inter/files/inter-latin-400-normal.woff2'));
const KEY = '1111111111111111';
const TEST_SANS = { id: 'own:test-sans', family: 'Test Sans', faces: [
  { key: KEY, subfamily: 'Regular', weight: [400, 400], style: 'normal', format: 'ttf' }] };

async function fontsFixture(page) {
  const fixture = await installAppFixture(page);
  const library = [];
  const sent = { imports: [] };
  await page.route('**/api/fonts', async (route) => {
    if (route.request().method() === 'POST') {
      sent.imports.push(route.request().postDataBuffer()?.includes('TestSans-Regular.ttf'));
      if (!library.length) library.push(TEST_SANS);
      return route.fulfill({ json: { added: [{ ...TEST_SANS.faces[0], family: 'Test Sans', id: TEST_SANS.id }], already: 0, skipped: [],
        families: library } });
    }
    return route.fulfill({ json: { families: library } });
  });
  await page.route(`**/api/fonts/${KEY}`, (route) => route.fulfill({ body: FACE, contentType: 'font/ttf' }));
  return { fixture, sent };
}

async function save(page, fixture) {
  const n = fixture.proofSaves.length;
  await page.getByRole('button', { name: 'Save proof', exact: true }).click();
  await expect.poll(() => fixture.proofSaves.length).toBe(n + 1);
  return fixture.proofSaves[n].spec;
}

test('a font imported in Settings › Fonts is offered in Geo Proof and sets the proof', async ({ page }) => {
  const errors = [];
  page.on('pageerror', (error) => errors.push(error.message));
  const { fixture, sent } = await fontsFixture(page);

  await page.goto('/#settings');
  await page.getByRole('button', { name: 'Fonts', exact: true }).click();
  await expect(page.getByText('No fonts yet.', { exact: false })).toBeVisible();
  await page.locator('input[type=file][accept*=".ttf"]').setInputFiles({ name: 'TestSans-Regular.ttf', mimeType: 'font/ttf', buffer: FACE });
  await expect(page.getByRole('status').filter({ hasText: '1 added' })).toBeVisible();
  expect(sent.imports).toEqual([true]);
  const row = page.getByRole('listitem', { name: 'Font Test Sans', exact: true });
  await expect(row).toContainText('1 face');
  // the sample line is drawn in the font itself, which the page has loaded
  const loaded = () => page.evaluate(() => [...document.fonts]
    .filter((face) => face.family.replace(/"/g, '') === 'azimut-own-test-sans').map((face) => `${face.weight} ${face.status}`));
  await expect.poll(loaded).toEqual(['400 loaded']);

  await openProofWithPanel(page);
  await showProofTab(page, 'Style');
  const menu = page.getByLabel('proof font');
  await expect(menu.locator('optgroup[label="Your fonts"] option')).toHaveText(['Test Sans']);
  await menu.selectOption('own:test-sans');
  expect(await save(page, fixture)).toMatchObject({ font: 'own:test-sans' });
  await expect(page.getByText("This font isn't in Settings → Fonts on this computer", { exact: false })).toHaveCount(0);

  // the canvas's words are set in it
  const faces = () => page.evaluate(() => {
    const stage = window.Konva.stages.find((s) => s.container().isConnected);
    return [...new Set(stage.find('Text').map((text) => text.fontFamily()))];
  });
  await expect.poll(faces).toContain('"azimut-own-test-sans", system-ui, sans-serif');
  expect(errors).toEqual([]);
  fixture.expectNoUnexpectedRequests();
});
