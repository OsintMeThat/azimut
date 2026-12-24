import { test, expect } from '@playwright/test';
import { CASE_ID, PANEL_PATH, installAppFixture } from './app.fixture.js';

/**
 * A proof a program changed while its picture stood: Geo Proof draws the picture again from
 * the page as it reads now, never from the canvas before it, nor with a panel missing.
 */
const LOST = 'media/lost.png';
const SVG = '<svg xmlns="http://www.w3.org/2000/svg" width="640" height="360"><rect width="640" height="360" fill="#3c3c3c"/></svg>';
const specWith = (color, more = {}) => ({
  azimut_proof: 1, ink: 'page', title: 'Quay', notes: {}, legendOrder: [], pastes: [],
  panels: [{ id: 'p1', src: PANEL_PATH, caption: '', row: 0, scale: 1, natural: [640, 360] }],
  shapes: [{ id: 'mark', panel: 'p1', kind: 'rect', color, x: 100, y: 80, w: 300, h: 180, strokeWidth: 20 }],
  points: [{ coords: '', label: '', pov: false }], when: null, description: null, sources: null, material: [],
  updated_at: '2026-12-23T10:00:00Z', ...more,
});

const pixels = (page, base64, rgb) => page.evaluate(async ({ base64, rgb }) => {
  const image = new Image();
  image.src = `data:image/png;base64,${base64}`;
  await image.decode();
  const canvas = Object.assign(document.createElement('canvas'), { width: image.width, height: image.height });
  const ctx = canvas.getContext('2d');
  ctx.drawImage(image, 0, 0);
  const { data } = ctx.getImageData(0, 0, image.width, image.height);
  let count = 0;
  for (let i = 0; i < data.length; i += 4) {
    if (Math.abs(data[i] - rgb[0]) + Math.abs(data[i + 1] - rgb[1]) + Math.abs(data[i + 2] - rgb[2]) < 30) count++;
  }
  return count;
}, { base64, rgb });

async function open(page, held) {
  const drawn = [];
  await installAppFixture(page);
  await page.route('**/*', async (route) => {
    const { pathname } = new URL(route.request().url());
    const json = (body) => route.fulfill({ contentType: 'application/json', body: JSON.stringify(body) });
    if (pathname === `/files/${CASE_ID}/${PANEL_PATH}`) return route.fulfill({ contentType: 'image/svg+xml', body: SVG });
    if (pathname === `/files/${CASE_ID}/${LOST}`) return route.fulfill({ status: 404, body: '' });
    if (pathname === `/api/cases/${CASE_ID}/proofs/quay/picture`) {
      drawn.push(route.request().postDataJSON());
      delete held.spec.picture_behind;
      return json({ png: 'proofs/quay.png', thumb: null });
    }
    if (route.request().method() === 'GET' && pathname === `/api/cases/${CASE_ID}/proofs/quay`) return json(held.spec);
    if (pathname === `/api/cases/${CASE_ID}/entities/lookup`) {
      return json({ entity: { id: 'e_quay', type: 'proof', label: 'Quay', attrs: { spec: 'proofs/.meta/quay.json', path: 'proofs/quay.png' } } });
    }
    return route.fallback();
  });
  await page.goto('/#proof');
  await expect(page.locator('.tool-header').getByRole('button', { name: 'New proof', exact: true })).toBeVisible({ timeout: 15_000 });
  await page.evaluate(async () => {
    const { uiState } = await import('/src/lib/state.svelte.js');
    uiState.openProof = 'quay';
  });
  await expect(page.getByRole('textbox', { name: 'Proof name' })).toHaveValue('Quay');
  return drawn;
}

test('opening a changed proof draws its whole page', async ({ page }) => {
  const drawn = await open(page, { spec: specWith('#00ff00', { picture_behind: 'c1' }) });
  await expect.poll(() => drawn.length).toBe(1);
  expect(drawn[0].behind).toBe('c1');
  expect(await pixels(page, drawn[0].png_base64, [0, 255, 0])).toBeGreaterThan(5000);
  expect(await pixels(page, drawn[0].png_base64, [60, 60, 60])).toBeGreaterThan(20000);
});

test('a change to the open proof is in the picture, the page before it is not', async ({ page }) => {
  const held = { spec: specWith('#00ff00') };
  const drawn = await open(page, held);
  await page.waitForTimeout(400);
  held.spec = specWith('#ff0000', { picture_behind: 'c2', updated_at: '2026-12-23T10:01:00Z' });
  await page.evaluate(async (caseId) => {
    const { dispatch } = await import('/src/lib/events.js');
    dispatch({ type: 'changed', case_id: caseId });
  }, CASE_ID);
  await expect.poll(() => drawn.length).toBe(1);
  expect(await pixels(page, drawn[0].png_base64, [255, 0, 0])).toBeGreaterThan(5000);
  expect(await pixels(page, drawn[0].png_base64, [0, 255, 0])).toBe(0);
});

test('a panel that does not load leaves the picture as it was', async ({ page }) => {
  const spec = specWith('#00ff00', { picture_behind: 'c3' });
  spec.panels.push({ id: 'p2', src: LOST, caption: '', row: 0, scale: 1, natural: [640, 360] });
  const drawn = await open(page, { spec });
  await expect(page.locator('.panel-row')).toHaveCount(1);
  await page.waitForTimeout(1500);
  expect(drawn).toEqual([]);
});
