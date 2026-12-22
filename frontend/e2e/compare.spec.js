import { test, expect } from '@playwright/test';
import { awaitMapReady, CASE_ID, expectPostKind, installAppFixture, restingCamera } from './app.fixture.js';
import { STAMPS } from '../src/lib/icons/stamps.js';

async function openCompare(page, providerB = 'Esri World Imagery', { routes } = {}) {
  const fixture = await installAppFixture(page);
  // a spec's own answers, over the fixture's, before the page asks
  await routes?.(page);
  const errors = [];
  const saved = [];
  await page.route('**/api/satellite/providers', (route) => route.fulfill({ json: [
    { id: 'esri-world-imagery', label: 'Esri World Imagery', url: 'https://tiles.invalid/{z}/{x}/{y}.png', imagery: true, max_zoom: 19, tile_size: 256, oversample: 1, attribution: 'Browser fixture' },
    { id: 'esri-wayback', label: 'Esri Wayback', url: 'https://tiles.invalid/{z}/{x}/{y}.png', imagery: true, max_zoom: 19, tile_size: 256, oversample: 1, attribution: 'Browser fixture' },
  ] }));
  await page.route('**/api/satellite/wayback/releases', (route) => route.fulfill({ json: { releases: [{ release: 2, date: '2021-01-01' }, { release: 1, date: '2020-01-01' }] } }));
  page.on('pageerror', (error) => errors.push(error.message));
  await page.route('**/api/cases/*/compare/sessions', async (route) => {
    if (route.request().method() === 'POST') {
      saved.push(route.request().postDataJSON());
      await route.fulfill({ json: { name: 'Comparison', title: 'Comparison' } });
    } else await route.fulfill({ json: [] });
  });
  await page.route('**/compare/sessions/*/preview', (route) => route.fulfill({ json: { path: 'media/Comparison.png' } }));
  await page.goto('/#compare');
  // Compare opens on its default pair; these tests build their own.
  await expect(page.locator('.surface-shell').first()).toBeVisible();
  for (const letter of ['A', 'B']) {
    const remove = page.getByRole('button', { name: `Remove imagery ${letter}`, exact: true });
    if (await remove.count()) await remove.click();
  }
  await expect(page.locator('.empty-slot')).toHaveCount(2);
  for (const letter of ['A', 'B']) {
    await page.locator('.empty-slot').filter({ has: page.locator('.slot-letter', { hasText: letter }) }).click();
    await page.locator('.provider-card').filter({ hasText: letter === 'A' ? 'Esri World Imagery' : providerB }).click();
  }
  await awaitMapReady(page, 2);
  // the drawing rail starts folded, and these tests draw
  await page.getByRole('button', { name: 'Show the annotation tools', exact: true }).click();
  return { fixture, errors, saved };
}

test('opens on a Wayback release a year back against today’s World Imagery', async ({ page }) => {
  await installAppFixture(page);
  await page.route('**/api/satellite/providers', (route) => route.fulfill({ json: [
    { id: 'esri-world-imagery', label: 'Esri World Imagery', url: 'https://tiles.invalid/{z}/{x}/{y}.png', imagery: true, max_zoom: 19, tile_size: 256, oversample: 1, attribution: 'Browser fixture' },
    { id: 'esri-wayback', label: 'Esri Wayback', url: 'https://tiles.invalid/{z}/{x}/{y}.png', imagery: true, max_zoom: 19, tile_size: 256, oversample: 1, attribution: 'Browser fixture' },
  ] }));
  // a newest release no clock reaches, and one far older than a year
  await page.route('**/api/satellite/wayback/releases', (route) => route.fulfill({ json: { releases: [{ release: 2, date: '2099-01-01' }, { release: 1, date: '2020-01-01' }] } }));
  const history = [];
  page.on('request', (request) => request.url().includes('/wayback/changes') && history.push(request.url()));
  await page.goto('/#compare');
  await awaitMapReady(page, 2);
  await expect(page.locator('.empty-slot')).toHaveCount(0);
  await expect(page.locator('.wb-wrap .chip')).toContainText('2020-01-01');
  expect(history).toEqual([]);
});

test('linked maps keep annotations on the ground through pan, modes and save', async ({ page }) => {
  const { errors, saved } = await openCompare(page);
  const canvas = page.getByLabel('Annotations on imagery A', { exact: true });
  const box = await canvas.boundingBox();
  await page.getByTitle('Arrow (A)', { exact: true }).click();
  await page.mouse.move(box.x + box.width / 2, box.y + box.height / 2);
  await page.mouse.down();
  await page.mouse.move(box.x + box.width / 2 + 60, box.y + box.height / 2 + 40, { steps: 5 });
  await page.mouse.up();
  await expect(page.locator('.annotation-canvas .mark')).toHaveCount(2);
  // The drawn outline, not the transparent band laid over it to be grabbed:
  // both carry the same `d`, so a bare `path` matches two and settles nothing.
  const outline = canvas.locator('.mark > path:not(.edge)');
  const before = await outline.getAttribute('d');
  await page.mouse.move(box.x + 100, box.y + 100);
  await page.mouse.down();
  await page.mouse.move(box.x + 180, box.y + 140, { steps: 8 });
  await page.mouse.up();
  await expect(outline).not.toHaveAttribute('d', before);
  await expect.poll(async () => {
    const paths = await page.locator('.annotation-canvas .mark > path:not(.edge)').evaluateAll((nodes) => nodes.map((node) => node.getAttribute('d')));
    const numbers = paths.map((path) => path.match(/-?\d+(?:\.\d+)?/g).map(Number));
    return Math.max(...numbers[0].map((n, i) => Math.abs(n - numbers[1][i])));
  }).toBeLessThan(1);
  await page.getByRole('button', { name: 'Swipe', exact: true }).click();
  await expect(page.getByRole('slider', { name: 'Swipe divider on imagery' })).toBeVisible();
  await page.getByRole('button', { name: 'Fade', exact: true }).click();
  await expect(page.getByRole('slider', { name: 'B opacity' })).toBeVisible();
  await page.getByRole('button', { name: 'Blink', exact: true }).click();
  await page.getByRole('button', { name: 'Slow', exact: true }).click();
  await page.getByRole('button', { name: 'Save', exact: true }).click();
  await page.getByRole('dialog').getByRole('button', { name: 'Save comparison', exact: true }).click();
  await expect.poll(() => saved.length).toBe(1);
  expect(saved[0].spec.version).toBe(2);
  expect(saved[0].spec.blink.interval).toBe(1600);
  expect(saved[0].spec.annotations[0].points[0][0]).toBeCloseTo(2.2945, 2);
  expect(saved[0].spec.annotations[0].points[0][1]).toBeCloseTo(48.8584, 2);
  await expect(page.getByText('Comparison and animated preview saved to the case', { exact: true })).toBeVisible();
  await page.screenshot({ path: test.info().outputPath('compare.png') });
  expect(errors).toEqual([]);
});

test('a measure takes two clicks, its far end following the pointer between them', async ({ page }) => {
  const { errors } = await openCompare(page);
  const canvas = page.getByLabel('Annotations on imagery A', { exact: true });
  const box = await canvas.boundingBox();
  await page.getByTitle('Measure (M)', { exact: true }).click();
  await page.mouse.click(box.x + 80, box.y + 80);
  await page.mouse.move(box.x + 200, box.y + 120, { steps: 4 });
  // drawn on the map it was started on, until the second click lays it on both
  await expect(page.locator('.annotation-canvas .mark')).toHaveCount(1);
  await page.mouse.click(box.x + 200, box.y + 120);
  await expect(page.locator('.annotation-canvas .mark')).toHaveCount(2);
  await expect(canvas.locator('.mark text').first()).toHaveText(/\d.*(m|km)$/);
  // the tool is put down, so the next click is the map's and draws nothing
  await expect(canvas).not.toHaveClass(/drawing/);
  await page.mouse.click(box.x + 260, box.y + 60);
  await expect(page.locator('.annotation-canvas .mark')).toHaveCount(2);
  expect(errors).toEqual([]);
});

test('stamps a numbered marker and a symbol on the ground, and saves both', async ({ page }) => {
  const { errors, saved } = await openCompare(page);
  const canvas = page.getByLabel('Annotations on imagery A', { exact: true });
  const box = await canvas.boundingBox();
  const at = (dx, dy) => [box.x + box.width / 2 + dx, box.y + box.height / 2 + dy];

  // Two markers: one press each, the tool staying in hand between them.
  await page.getByTitle('Numbered marker (N)', { exact: true }).click();
  await page.mouse.click(...at(-40, 0));
  await page.mouse.click(...at(40, 0));
  await expect(canvas.locator('.numeral')).toHaveCount(2);
  expect(await canvas.locator('.numeral').allTextContents()).toEqual(['1', '2']);

  // A colour picked with the stamp still in hand is for the *next* marker, so
  // its series starts at 1 and the two already down keep the colour they have.
  await page.getByTitle('Annotation colour', { exact: true }).click();
  await page.getByLabel('Colour #22c55e').click();
  await page.mouse.click(...at(0, -40));
  expect(await canvas.locator('.numeral').allTextContents()).toEqual(['1', '2', '1']);

  // The symbol button opens its grid with the tool; a glyph picked, then stamped.
  await page.getByTitle('Symbol (S)', { exact: true }).click();
  await page.locator('.flyout.glyphs').getByRole('button', { name: 'Impact', exact: true }).click();
  await page.mouse.click(...at(0, 50));
  await expect(canvas.locator('.mark')).toHaveCount(4);

  // The symbol button is also its picker: with the stamp in hand it opens the
  // grid again, and the press with the grid open is the one that puts it down.
  await page.getByTitle('Symbol (S)', { exact: true }).click();
  await expect(page.locator('.flyout.glyphs')).toBeVisible();
  await page.getByTitle('Symbol (S)', { exact: true }).click();
  await expect(page.getByTitle('Select and move (V)', { exact: true })).toHaveAttribute('aria-pressed', 'true');
  // …and every other tool puts itself down on the second press
  await page.getByTitle('Numbered marker (N)', { exact: true }).click();
  await page.getByTitle('Numbered marker (N)', { exact: true }).click();
  await expect(page.getByTitle('Select and move (V)', { exact: true })).toHaveAttribute('aria-pressed', 'true');

  await page.getByRole('button', { name: 'Save', exact: true }).click();
  await page.getByRole('dialog').getByRole('button', { name: 'Save comparison', exact: true }).click();
  await expect.poll(() => saved.length).toBe(1);
  const marks = saved[0].spec.annotations;
  expect(marks.map((mark) => mark.kind)).toEqual(['number', 'number', 'number', 'icon']);
  expect(marks.map((mark) => mark.number)).toEqual([1, 2, 1, 1]);
  expect(marks.map((mark) => mark.colour)).toEqual(
    ['#f6a81a', '#f6a81a', '#22c55e', '#22c55e']
  );
  expect(marks[3].glyph).toBe('impact');
  expect(marks[0].points).toHaveLength(1);
  expect(errors).toEqual([]);
});

test("stamps a vehicle model from Geo Proof's picker, turns it, and reopens it beside the old symbols", async ({ page }) => {
  const { errors, saved } = await openCompare(page);
  const canvas = page.getByLabel('Annotations on imagery A', { exact: true });
  const box = await canvas.boundingBox();
  const cx = box.x + box.width / 2;
  const cy = box.y + box.height / 2;

  // Geo Proof's grouped picker, its models seen from above: no view to choose.
  await page.getByTitle('Symbol (S)', { exact: true }).click();
  const picker = page.locator('.flyout.glyphs');
  await expect(picker.locator('h3')).toHaveText(['Marks', 'Vehicles', 'Events', 'Places', 'People']);
  await expect(picker.getByRole('radiogroup')).toHaveCount(0);
  await expect(picker.getByRole('button', { name: 'Tank', exact: true }).locator('svg path').first()).toBeAttached();
  await page.screenshot({ path: test.info().outputPath('picker.png') });
  await picker.getByRole('button', { name: 'Tank', exact: true }).click();
  await expect(picker).toHaveCount(0);

  // Stamped nose up, on both pictures.
  await page.mouse.click(cx, cy);
  await expect(page.locator('.annotation-canvas .model-art svg')).toHaveCount(2);
  await page.getByTitle('Select and move (V)', { exact: true }).click();
  await expect(canvas.locator('.heading')).toHaveText('0° N');

  // The grip past its nose turns it on its point; Shift lands it on 90°.
  const grip = canvas.locator('.turn circle').last();
  const at = await grip.boundingBox();
  await page.mouse.move(at.x + at.width / 2, at.y + at.height / 2);
  await page.mouse.down();
  await page.keyboard.down('Shift');
  await page.mouse.move(cx + 40, cy - 30, { steps: 4 });
  await page.mouse.move(cx + 60, cy + 2, { steps: 6 });
  await page.mouse.up();
  await page.keyboard.up('Shift');
  await expect(canvas.locator('.heading')).toHaveText('90° E');
  const turned = await canvas.locator('.model-art svg').getAttribute('viewBox');
  await page.screenshot({ path: test.info().outputPath('turned.png') });

  await page.getByRole('button', { name: 'Save', exact: true }).click();
  await page.getByRole('dialog').getByRole('button', { name: 'Save comparison', exact: true }).click();
  await expect.poll(() => saved.length).toBe(1);
  const [tank] = saved[0].spec.annotations;
  expect(tank).toMatchObject({ kind: 'icon', glyph: 'model-tank', angle: 90 });
  expect(tank.heading).toBeUndefined();

  // Reopened from disk beside two symbols saved before the picker: an old stamp,
  // and a name no build knows, which still draws as the pin.
  const old = (id, glyph, lon) => ({ id, kind: 'icon', side: 'both', colour: '#38bdf8', points: [[lon, tank.points[0][1]]],
    stroke_width: 3, fill_opacity: 0, font_size: 16, text: '', number: 1, glyph, angle: 0 });
  const spec = { ...saved[0].spec, annotations: [tank, old('truck', 'truck', tank.points[0][0] - 0.0004),
    old('junk', 'not-a-symbol', tank.points[0][0] + 0.0004)] };
  await page.route('**/api/cases/*/compare/sessions', (route) => route.fulfill({
    json: [{ name: 'Comparison', title: 'Comparison', mode: 'side' }] }));
  await page.route('**/api/cases/*/compare/sessions/Comparison', (route) => route.fulfill({
    json: { title: 'Comparison', spec } }));
  await page.reload();
  await expect(page.locator('.surface-shell').first()).toBeVisible();
  await page.getByRole('button', { name: 'Open', exact: true }).click();
  await page.locator('.session-open').click();
  await awaitMapReady(page, 2);
  const reopened = page.getByLabel('Annotations on imagery A', { exact: true });
  await expect(reopened.locator('.mark')).toHaveCount(3);
  await expect(reopened.locator('.model-art svg')).toHaveAttribute('viewBox', turned);
  // The old stamps draw their own drawing, halo, body and carved details, as before.
  const parts = (index) => reopened.locator('.mark').nth(index).locator('g > path');
  const truck = STAMPS.find((stamp) => stamp.name === 'truck');
  const pin = STAMPS.find((stamp) => stamp.name === 'point');
  expect(await parts(1).evaluateAll((nodes) => nodes.map((node) => node.getAttribute('d'))))
    .toEqual([truck.fill, truck.fill, truck.cut]);
  await expect(parts(1).nth(1)).toHaveAttribute('fill', '#38bdf8');
  await expect(parts(1).nth(1)).toHaveAttribute('fill-rule', 'evenodd');
  expect(await parts(2).evaluateAll((nodes) => nodes.map((node) => node.getAttribute('d'))))
    .toEqual([pin.fill, pin.fill, pin.cut]);
  await page.screenshot({ path: test.info().outputPath('reopened.png') });
  expect(errors).toEqual([]);
});

test('an export frame can be drawn across every overlaid reading mode', async ({ page }) => {
  const { errors, saved } = await openCompare(page);

  for (const mode of ['Fade', 'Swipe', 'Blink']) {
    await page.getByRole('button', { name: mode, exact: true }).click();
    await page.getByRole('button', { name: 'Export', exact: true }).click();
    const dialog = page.getByRole('dialog', { name: 'Export a copy' });
    await dialog.getByRole('button', { name: /^(Draw|Redraw)…$/ }).click();

    const stage = await page.locator('.compare-stage').boundingBox();
    const overlay = page.locator('.compare-stage > .export-frame.drawing');
    await expect(overlay).toBeVisible();
    const frame = await overlay.boundingBox();
    expect(frame.x).toBeCloseTo(stage.x, 0);
    expect(frame.width).toBeCloseTo(stage.width, 0);
    await page.mouse.move(stage.x + stage.width * 0.2, stage.y + stage.height * 0.2);
    await page.mouse.down();
    await page.mouse.move(stage.x + stage.width * 0.8, stage.y + stage.height * 0.75, { steps: 5 });
    await page.mouse.up();

    await expect(dialog).toBeVisible();
    await expect(dialog.locator('.destination-actions').getByRole('button')).toHaveText(['Redraw…', 'Clear']);
    await dialog.getByRole('button', { name: 'Close', exact: true }).click();
  }

  await page.getByRole('button', { name: 'Save', exact: true }).click();
  await page.getByRole('dialog', { name: 'Save comparison' })
    .getByRole('button', { name: 'Save comparison', exact: true }).click();
  await expect.poll(() => saved.length).toBe(1);
  expect(saved[0].spec.frame.points).toHaveLength(2);
  expect(errors).toEqual([]);
});

test('spectral frames are requested only by Run, including after reopening and moving', async ({ page }) => {
  await installAppFixture(page);
  const errors = [];
  const requests = [];
  page.on('pageerror', (error) => errors.push(error.message));
  await page.route('**/api/satellite/providers', (route) => route.fulfill({ json: [
    { id: 'sentinel2', label: 'Sentinel-2', url: 'https://tiles.invalid/{z}/{x}/{y}.png',
      imagery: true, max_zoom: 19, tile_size: 256, oversample: 1, attribution: 'Browser fixture' },
  ] }));
  await page.route('**/api/satellite/sentinel/**', (route) => route.fulfill({ json:
    route.request().url().includes('/layers') ? { layers: [{ id: 'TRUE_COLOR', title: 'True colour' }] } : { days: [] },
  }));
  const side = (day) => ({ present: true, provider: 'sentinel2', overlays: [],
    sentinel: { layer: 'TRUE_COLOR', date: day, maxcc: 100 } });
  await page.route('**/api/cases/*/compare/sessions', (route) => route.fulfill({ json: [{ name: 'Spectral', title: 'Spectral', mode: 'change' }] }));
  await page.route('**/api/cases/*/compare/sessions/Spectral', (route) => route.fulfill({ json: {
    title: 'Spectral', spec: { version: 2, camera: { lat: 48.8584, lon: 2.2945, zoom: 16, bearing: 35 },
      mode: 'change', change_assist: { method: 'index' }, a: side('2026-08-01'), b: side('2026-09-01') },
  } }));
  await page.route('**/api/compare/sentinel-frame', async (route) => {
    const body = route.request().postDataJSON();
    requests.push(body);
    const png = await page.evaluate(({ width, height }) => {
      const canvas = document.createElement('canvas');
      canvas.width = width; canvas.height = height;
      const ctx = canvas.getContext('2d');
      ctx.fillStyle = 'rgb(128,4,0)';
      ctx.fillRect(0, 0, width, height);
      return canvas.toDataURL().split(',')[1];
    }, body);
    await route.fulfill({ contentType: 'image/png', body: Buffer.from(png, 'base64') });
  });
  await page.goto('/#compare');
  await page.getByRole('button', { name: 'Open', exact: true }).click();
  await page.locator('.session-open').click();
  await awaitMapReady(page, 2);
  // Reopening a Difference session brings its strip with it; nothing to click.
  await expect(page.getByLabel('Difference', { exact: true })).toBeVisible();
  await expect(page.locator('button[aria-label="Reset to north"] + button')).toHaveText('35°');
  await page.getByRole('button', { name: 'Difference settings', exact: true }).click();
  await expect(page.getByLabel('Method', { exact: true })).toHaveValue('index');
  expect(requests).toHaveLength(0);
  // Nothing held covers this view, so Read is lit and the legend asks for it.
  const read = page.locator('.difference-bar button.read');
  await expect(read).toHaveText('Read');
  await expect(read).toHaveClass(/\bdue\b/);
  await expect(page.locator('.change-legend')).toContainText('Not read yet, press Read');
  // Read sits on the strip, so pressing it leaves the settings open.
  await read.click();
  await expect(page.locator('.secondary .change-map')).toBeVisible({ timeout: 20000 });
  await expect(page.locator('aside.settings')).toBeVisible();
  expect(requests.map((request) => request.day)).toEqual(['2026-08-01', '2026-09-01']);
  const box = await page.locator('.compare-stage').boundingBox();
  await page.mouse.move(box.x + 100, box.y + 100);
  await page.mouse.down();
  await page.mouse.move(box.x + 180, box.y + 130, { steps: 8 });
  await page.mouse.up();
  // The settings stay up through a pan, and the pan spent nothing.
  await expect(page.locator('aside.settings')).toBeVisible();
  await expect(page.locator('.secondary .change-map')).not.toHaveCSS('transform', 'none');
  // The reading followed on the frames it holds, and Read says there is nothing to do.
  await expect(read).toHaveText('Up to date');
  await expect(read).toBeDisabled();
  expect(requests).toHaveLength(2);
  // Choosing another index is asking for it: its bands come without a second
  // press, and the follow-up the choice schedules does not throw them away.
  await page.locator('aside.settings select').nth(1).selectOption('nbr');
  await expect.poll(() => requests.length).toBe(4);
  expect(requests.slice(2).map((request) => request.product)).toEqual(['nbr', 'nbr']);
  await expect(read).toHaveText('Up to date', { timeout: 20000 });
  // The cloud filter reads Sentinel-2's own classification, so switching it on
  // over a picture method asks for the sky then and there, rather than leaving
  // an unfiltered reading up behind an "on" switch.
  await page.getByLabel('Method', { exact: true }).selectOption('colour');
  await page.getByRole('button', { name: /Clouds & shadows/ }).click();
  await expect.poll(() => requests.length).toBe(6);
  expect(requests.slice(4).map((request) => request.product)).toEqual(['sky', 'sky']);
  expect(errors).toEqual([]);
});

test('the cloud filter reads the sky at 20 m, keeps a Read the map moved under, and follows the map once it rests', async ({ page }) => {
  await installAppFixture(page);
  const errors = [];
  const requests = [];
  let slow = 0;
  page.on('pageerror', (error) => errors.push(error.message));
  await page.setViewportSize({ width: 1600, height: 900 });
  await page.route('**/api/satellite/providers', (route) => route.fulfill({ json: [
    { id: 'sentinel2', label: 'Sentinel-2', url: 'https://tiles.invalid/{z}/{x}/{y}.png',
      imagery: true, max_zoom: 19, tile_size: 256, oversample: 1, attribution: 'Browser fixture' },
  ] }));
  await page.route('**/api/satellite/sentinel/**', (route) => route.fulfill({ json:
    route.request().url().includes('/layers') ? { layers: [{ id: 'TRUE_COLOR', title: 'True colour' }] } : { days: [] },
  }));
  const side = (day) => ({ present: true, provider: 'sentinel2', overlays: [],
    sentinel: { layer: 'TRUE_COLOR', date: day, maxcc: 100 } });
  await page.route('**/api/cases/*/compare/sessions', (route) => route.fulfill({ json: [{ name: 'Clouds', title: 'Clouds', mode: 'change' }] }));
  await page.route('**/api/cases/*/compare/sessions/Clouds', (route) => route.fulfill({ json: {
    title: 'Clouds', spec: { version: 2, camera: { lat: 48.8584, lon: 2.2945, zoom: 14, bearing: 0 }, mode: 'change',
      change_assist: { method: 'colour', ignore_clouds: true, ignore_shadows: true },
      a: side('2026-08-01'), b: side('2026-09-01') },
  } }));
  await page.route('**/api/compare/sentinel-frame', async (route) => {
    const body = route.request().postDataJSON();
    requests.push(body);
    const png = await page.evaluate(({ width, height }) => {
      const canvas = document.createElement('canvas');
      canvas.width = width; canvas.height = height;
      const ctx = canvas.getContext('2d');
      ctx.fillStyle = 'rgb(128,4,0)';
      ctx.fillRect(0, 0, width, height);
      return canvas.toDataURL().split(',')[1];
    }, body);
    if (slow) await new Promise((resolve) => setTimeout(resolve, slow));
    await route.fulfill({ contentType: 'image/png', body: Buffer.from(png, 'base64') });
  });
  await page.goto('/#compare');
  await page.getByRole('button', { name: 'Open', exact: true }).click();
  await page.locator('.session-open').click();
  await awaitMapReady(page, 2);
  const read = page.locator('.difference-bar button.read');
  const map = await page.locator('.compare-stage .surface-shell').first().boundingBox();
  const pan = async (dx) => {
    const x = map.x + map.width / 2;
    const y = map.y + map.height / 2;
    await page.mouse.move(x, y);
    await page.mouse.down();
    await page.mouse.move(x + dx, y, { steps: 10 });
    await page.mouse.up();
  };
  await expect(read).toHaveText('Read');

  // Bands slow to come, and the map nudged while they do: the read still lands.
  slow = 2500;
  await read.click();
  await page.waitForTimeout(400);
  await pan(30);
  await expect(read).toHaveText('Up to date', { timeout: 15000 });
  expect(requests).toHaveLength(2);
  slow = 0;

  // The sky is asked for at the classification's own 20 m, not the screen's.
  // a Mercator metre is 1/cos(latitude) of a ground one, and cos(latitude) = 1/cosh(y/R)
  const ground = (asked) => (asked.east - asked.west) / asked.width / Math.cosh((asked.north + asked.south) / 2 / 6378137);
  expect(requests.map((asked) => asked.product)).toEqual(['sky', 'sky']);
  for (const asked of requests) expect(ground(asked)).toBeGreaterThan(19);

  // So its margin reaches a whole view: a third of the map away is still free.
  await pan(Math.round(map.width / 3));
  await page.waitForTimeout(300);
  await expect(read).toHaveText('Up to date', { timeout: 15000 });
  expect(requests).toHaveLength(2);

  // Far past it, the pair already read follows: its sky comes once the map
  // rests, and only then, however many drags it took to get there.
  const sweep = async () => {
    const y = map.y + map.height / 2;
    await page.mouse.move(map.x + 20, y);
    await page.mouse.down();
    await page.mouse.move(map.x + map.width - 20, y, { steps: 10 });
    await page.mouse.up();
  };
  for (let drag = 0; drag < 3; drag += 1) await sweep();
  await expect.poll(() => requests.length, { timeout: 15000 }).toBe(4);
  await page.waitForTimeout(1500);
  expect(requests).toHaveLength(4);
  await expect(read).toHaveText('Up to date', { timeout: 15000 });
  expect(requests.slice(2).map((asked) => asked.product)).toEqual(['sky', 'sky']);
  expect(errors).toEqual([]);
});

test('changes run in the worker and export a composed PNG', async ({ page }) => {
  const { errors } = await openCompare(page, 'Esri Wayback');
  const exports = [];
  await page.route('**/api/cases/*/plates', async (route) => {
    exports.push(route.request().postDataJSON());
    await route.fulfill({ json: { file: 'comparison.png', path: '' } });
  });
  await page.getByRole('button', { name: 'Difference', exact: true }).click();
  await expect(page.locator('.secondary .change-map')).toBeVisible({ timeout: 20000 });
  await expect(page.locator('.change-legend')).toContainText('highlighted');
  // Highlights that come and go are easier to catch over busy imagery.
  await page.getByRole('button', { name: 'Blink the highlights', exact: true }).click();
  await expect(page.locator('.secondary .change-map')).toBeHidden();
  await expect(page.locator('.secondary .change-map')).toBeVisible();
  await page.getByRole('button', { name: 'Stop blinking the highlights', exact: true }).click();
  await expect(page.locator('.secondary .change-map')).toBeVisible();
  await page.getByRole('button', { name: 'Difference settings', exact: true }).click();
  await page.getByLabel('Method', { exact: true }).selectOption('structure');
  await expect(page.locator('aside.settings .readout')).toContainText('coverage');
  await page.keyboard.press('Escape');
  await page.getByRole('button', { name: 'Export', exact: true }).click();
  await page.getByRole('button', { name: 'Export copy', exact: true }).click();
  await expect.poll(() => exports.length).toBe(1);
  expect(Buffer.from(exports[0].png, 'base64').subarray(1, 4).toString()).toBe('PNG');
  expect(errors).toEqual([]);
});

/** Compare's To Post, its kept image answered as the server files it in the case. */
async function keptToPost(page) {
  const kept = [];
  const opened = await openCompare(page, 'Esri Wayback', { routes: async (route) => {
    await route.route('**/api/cases/*/compare/sessions/*/images', async (request) => {
      const body = request.request().postDataBuffer().toString('latin1');
      kept.push(body);
      const format = body.match(/name="format"\r\n\r\n(\w+)/)?.[1];
      await request.fulfill({ json: { path: format === 'png' ? 'media/Comparison.png' : `media/Comparison ${format}.gif`, entity: 'kept-1' } });
    });
    await route.route(`**/files/${CASE_ID}/media/Comparison*`, (request) => request.fulfill({ contentType: 'image/svg+xml',
      body: '<svg xmlns="http://www.w3.org/2000/svg" width="320" height="200"><rect width="100%" height="100%" fill="#6b5b3e"/></svg>' }));
  } });
  return { ...opened, kept };
}

test('To Post keeps the comparison in the case and opens a Compare post carrying it', async ({ page }) => {
  const { errors, kept, saved } = await keptToPost(page);
  await page.getByRole('button', { name: 'Export', exact: true }).click();
  const dialog = page.getByRole('dialog', { name: 'Export a copy' });
  await dialog.getByRole('button', { name: 'To Post', exact: true }).click();
  await expect.poll(() => kept.length).toBe(1);
  // the pair is saved first, then its PNG kept under it, never written out
  expect(saved).toHaveLength(1);
  expect(kept[0]).toContain('name="format"\r\n\r\npng');
  expect(kept[0]).toContain('name="reuse"\r\n\r\ntrue');
  await expectPostKind(page, 'Compare');
  await expect(page.locator('.first-media .attach-chip a')).toHaveText('Comparison.png');
  await expect(page.locator('.first-pics img')).toHaveCount(1);
  expect(errors).toEqual([]);
});

test('a Blink GIF goes To Post alone, as the one video a post holds', async ({ page }) => {
  const { errors, kept } = await keptToPost(page);
  await page.getByRole('button', { name: 'Export', exact: true }).click();
  const dialog = page.getByRole('dialog', { name: 'Export a copy' });
  await dialog.getByRole('radio', { name: /GIF · Blink/ }).check();
  await dialog.getByRole('button', { name: 'To Post', exact: true }).click();
  await expect.poll(() => kept.length).toBe(1);
  expect(kept[0]).toContain('name="format"\r\n\r\nblink');
  expect(kept[0]).toContain('name="image_b"');
  await expectPostKind(page, 'Compare');
  await expect(page.locator('.first-media .attach-chip')).toHaveCount(1);
  await expect(page.locator('.first-media .attach-chip a')).toHaveText('Comparison blink.gif');
  expect(errors).toEqual([]);
});

test('a Difference GIF sends the visible palette and annotation colour to the encoder', async ({ page }) => {
  const { errors } = await openCompare(page, 'Esri Wayback');
  const canvas = page.getByLabel('Annotations on imagery A', { exact: true });
  const box = await canvas.boundingBox();
  await page.getByTitle('Numbered marker (N)', { exact: true }).click();
  await page.mouse.click(box.x + box.width / 2, box.y + box.height / 2);
  await expect(canvas.locator('.numeral')).toHaveCount(1);

  await page.getByRole('button', { name: 'Difference', exact: true }).click();
  await expect(page.locator('.secondary .change-map')).toBeVisible({ timeout: 20000 });
  await page.getByRole('button', { name: 'Difference settings', exact: true }).click();
  await page.getByRole('tab', { name: 'Display' }).click();
  await page.locator('aside.settings label').filter({ hasText: 'Palette' })
    .locator('select').selectOption('colourblind');
  await page.keyboard.press('Escape');

  const requests = [];
  await page.route('**/api/cases/*/compare/gif', async (route) => {
    requests.push(route.request().postDataBuffer().toString('latin1'));
    await route.fulfill({ json: { file: 'comparison.gif', path: '/tmp/exports' } });
  });
  await page.getByRole('button', { name: 'Export', exact: true }).click();
  await page.getByRole('radio', { name: /GIF · Slide/ }).check();
  await page.getByRole('button', { name: 'Export copy', exact: true }).click();

  await expect.poll(() => requests.length).toBe(1);
  const keep = requests[0].match(/name="keep"\r\n\r\n([^\r]+)/)?.[1].split(',');
  expect(keep?.slice(0, 3)).toEqual(['#0072b2', '#e69f00', '#cc79a7']);
  expect(keep).toContain('#f6a81a');
  expect(requests[0]).toContain('name="image_a"');
  expect(requests[0]).toContain('name="image_b"');
  expect(errors).toEqual([]);
});

/** Turn the shared camera to an exact bearing from the compass. */
async function turnTo(page, degrees) {
  await page.getByTitle('Click to type an exact angle', { exact: true }).first().click();
  const input = page.getByLabel('Set bearing in degrees', { exact: true });
  await input.fill(String(degrees));
  await input.press('Enter');
  await expect(page.getByTitle('Click to type an exact angle', { exact: true }).first())
    .toContainText(`${degrees}`);
}

/** The corners of an outline path, as [x, y] pairs. */
const cornersOf = (d) => [...d.matchAll(/(-?[\d.]+),(-?[\d.]+)/g)].map((m) => [Number(m[1]), Number(m[2])]);
const length = (a, b) => Math.hypot(b[0] - a[0], b[1] - a[1]);

test('on a turned map a box runs along the screen, and turns from its grip', async ({ page }) => {
  const { errors, saved } = await openCompare(page);
  await turnTo(page, 30);
  const canvas = page.getByLabel('Annotations on imagery A', { exact: true });
  const box = await canvas.boundingBox();
  const cx = box.x + box.width / 2;
  const cy = box.y + box.height / 2;
  await page.getByTitle('Box (R)', { exact: true }).click();
  await page.mouse.move(cx - 80, cy - 40);
  await page.mouse.down();
  await page.mouse.move(cx + 80, cy + 40, { steps: 6 });
  await page.mouse.up();

  const outline = canvas.locator('.mark > path:not(.edge)');
  const drawn = cornersOf(await outline.getAttribute('d'));
  // Along the screen it was drawn on: level sides, the size the drag covered.
  expect(drawn).toHaveLength(4);
  expect(Math.abs(drawn[1][1] - drawn[0][1])).toBeLessThan(1);
  expect(length(drawn[0], drawn[1])).toBeCloseTo(160, -1);
  expect(length(drawn[1], drawn[2])).toBeCloseTo(80, -1);

  // A quarter turn from the grip stands it on end about its centre.
  const grip = canvas.locator('.turn circle').last();
  const at = await grip.boundingBox();
  await page.mouse.move(at.x + at.width / 2, at.y + at.height / 2);
  await page.mouse.down();
  await page.mouse.move(cx + 90, cy, { steps: 8 });
  await page.mouse.up();
  const turned = cornersOf(await outline.getAttribute('d'));
  const xs = turned.map((point) => point[0] - box.x);
  const ys = turned.map((point) => point[1] - box.y);
  expect(Math.max(...xs) - Math.min(...xs)).toBeCloseTo(80, -1);
  expect(Math.max(...ys) - Math.min(...ys)).toBeCloseTo(160, -1);

  await page.getByRole('button', { name: 'Save', exact: true }).click();
  await page.getByRole('dialog').getByRole('button', { name: 'Save comparison', exact: true }).click();
  await expect.poll(() => saved.length).toBe(1);
  // Drawn with the map turned 30° clockwise (compass 330° up), then a quarter turn.
  expect(saved[0].spec.annotations[0].angle).toBeCloseTo(60, 0);
  expect(errors).toEqual([]);
});

test('a drag inside a box pans the map, and a right-click on the box opens its point menu', async ({ page }) => {
  const { errors } = await openCompare(page);
  const canvas = page.getByLabel('Annotations on imagery A', { exact: true });
  const box = await canvas.boundingBox();
  const cx = box.x + box.width / 2;
  const cy = box.y + box.height / 2;
  // A marker off to the side stays on the ground, so it tells whether the map moved.
  await page.getByTitle('Numbered marker (N)', { exact: true }).click();
  await page.mouse.click(cx + 200, cy + 120);
  await page.getByTitle('Box (R)', { exact: true }).click();
  await page.mouse.move(cx - 100, cy - 60);
  await page.mouse.down();
  await page.mouse.move(cx + 100, cy + 60, { steps: 6 });
  await page.mouse.up();

  const outline = canvas.locator('.mark > path.body');
  const numeral = canvas.locator('.numeral');
  const markerAt = async () => [Number(await numeral.getAttribute('x')), Number(await numeral.getAttribute('y'))];
  const boxBefore = cornersOf(await outline.getAttribute('d'));
  const markerBefore = await markerAt();

  // Well inside the box, away from its outline: the drag is the map's.
  await page.mouse.move(cx - 20, cy);
  await page.mouse.down();
  await page.mouse.move(cx + 40, cy + 30, { steps: 8 });
  await page.mouse.up();
  await expect.poll(async () => (await markerAt())[0] - markerBefore[0]).toBeGreaterThan(30);
  // the map glides on after the release: both are read once it has come to rest
  let last = null;
  await expect.poll(async () => {
    const now = String(await markerAt());
    const still = now === last;
    last = now;
    return still;
  }, { intervals: [150] }).toBe(true);
  const markerAfter = await markerAt();
  const boxAfter = cornersOf(await outline.getAttribute('d'));
  // The box went with the ground and no further: it was not picked up.
  expect(boxAfter[0][0] - boxBefore[0][0]).toBeCloseTo(markerAfter[0] - markerBefore[0], 0);
  expect(boxAfter[0][1] - boxBefore[0][1]).toBeCloseTo(markerAfter[1] - markerBefore[1], 0);

  // Its outline answers a right-click with the menu of the point under it.
  const [left, right] = [boxAfter[0], boxAfter[1]];
  await page.mouse.click(box.x + (left[0] + right[0]) / 2, box.y + (left[1] + right[1]) / 2, { button: 'right' });
  await expect(page.getByRole('menu', { name: 'This point' })).toBeVisible();
  expect(errors).toEqual([]);
});

test('the export frame keeps its shape when the camera turns, and still exports', async ({ page }) => {
  // Tall enough for the frame's four corners to stay in view once it is turned.
  await page.setViewportSize({ width: 1600, height: 1100 });
  const { errors } = await openCompare(page);
  const exports = [];
  await page.route('**/api/cases/*/plates', async (route) => {
    exports.push(route.request().postDataJSON());
    await route.fulfill({ json: { file: 'comparison.png', path: '' } });
  });
  await page.getByRole('button', { name: 'Fade', exact: true }).click();
  await page.getByRole('button', { name: 'Export', exact: true }).click();
  const dialog = page.getByRole('dialog', { name: 'Export a copy' });
  await dialog.getByRole('button', { name: 'Draw…', exact: true }).click();
  const stage = await page.locator('.compare-stage').boundingBox();
  const cx = stage.x + stage.width / 2;
  const cy = stage.y + stage.height / 2;
  await page.mouse.move(cx - 170, cy - 110);
  await page.mouse.down();
  await page.mouse.move(cx + 170, cy + 110, { steps: 5 });
  await page.mouse.up();
  await dialog.getByRole('button', { name: 'Close', exact: true }).click();

  const edge = page.locator('.compare-stage > .export-frame .edge');
  const [a, b, c, d] = cornersOf(await edge.getAttribute('d'));
  await turnTo(page, 40);
  await expect.poll(async () => cornersOf(await edge.getAttribute('d'))[0][1]).not.toBeCloseTo(a[1], 0);
  const [e, f, g, h] = cornersOf(await edge.getAttribute('d'));
  // Same sides and diagonals: turned with the ground, not stretched to the screen.
  expect(length(e, f)).toBeCloseTo(length(a, b), 0);
  expect(length(f, g)).toBeCloseTo(length(b, c), 0);
  expect(length(e, g)).toBeCloseTo(length(f, h), 0);
  expect(length(e, g)).toBeCloseTo(length(a, c), 0);
  expect(d).toBeTruthy();

  await page.getByRole('button', { name: 'Export', exact: true }).click();
  await page.getByRole('button', { name: 'Export copy', exact: true }).click();
  await expect.poll(() => exports.length).toBe(1);
  const png = Buffer.from(exports[0].png, 'base64');
  // Upright as drawn: the picture is the frame's own width, not the turned box around it.
  expect(png.readUInt32BE(16)).toBe(Math.round(length(a, b)));
  expect(errors).toEqual([]);
});

test("Difference's settings dock on the right over map B, stay put through a read and a pan", async ({ page }) => {
  const { errors } = await openCompare(page, 'Esri Wayback');
  await page.getByRole('button', { name: 'Difference', exact: true }).click();
  await expect(page.locator('.secondary .change-map')).toBeVisible({ timeout: 20000 });
  const stage = page.locator('.compare-stage');
  const mapsBefore = await page.locator('.surface-shell.secondary').boundingBox();
  await page.getByRole('button', { name: 'Difference settings', exact: true }).click();
  const panel = page.locator('aside.settings');
  await expect(panel).toBeVisible();
  const before = await panel.boundingBox();
  const box = await stage.boundingBox();
  // Against the stage's right edge, from under B's card to the foot, over the
  // maps rather than narrowing them.
  const card = await page.locator('[aria-label="Imagery B"]').boundingBox();
  expect(box.x + box.width - (before.x + before.width)).toBeCloseTo(8, 0);
  expect(before.y).toBeGreaterThanOrEqual(card.y + card.height);
  expect(box.y + box.height - (before.y + before.height)).toBeCloseTo(8, 0);
  expect((await page.locator('.surface-shell.secondary').boundingBox()).width).toBeCloseTo(mapsBefore.width, 0);
  // What rides that corner steps aside, so the search, the camera and the legend stay in reach.
  for (const selector of ['.search-chip', '.camera-chip', '.change-legend']) {
    const chip = await page.locator(selector).boundingBox();
    expect(chip.x + chip.width, selector).toBeLessThanOrEqual(before.x);
  }

  // A read in flight used to widen the strip, and the panel hanging off it moved.
  await page.getByLabel('Method', { exact: true }).selectOption('structure');
  await expect(panel.locator('.readout')).toContainText('coverage', { timeout: 20000 });
  const after = await panel.boundingBox();
  expect(after.x).toBeCloseTo(before.x, 0);
  expect(after.y).toBeCloseTo(before.y, 0);
  expect(after.height).toBeCloseTo(before.height, 0);

  // Over the highlights, not under them.
  const inside = await page.evaluate(({ x, y }) =>
    !!document.elementFromPoint(x, y)?.closest('aside.settings'),
  { x: after.x + 20, y: after.y + 20 });
  expect(inside).toBe(true);

  // Tuning is watching the map answer: a press on the map leaves it up.
  await page.mouse.click(box.x + 80, box.y + 80);
  await expect(panel).toBeVisible();
  await page.keyboard.press('Escape');
  await expect(panel).toBeHidden();
  // Put away, the corner is B's own again.
  const search = await page.locator('.search-chip').boundingBox();
  expect(search.x + search.width).toBeGreaterThan(before.x);
  expect(errors).toEqual([]);
});

test('the right-click menu stays whole and on top in Swipe and Blink', async ({ page }) => {
  const { errors } = await openCompare(page);
  // Every row of the menu answers for itself: nothing else is painted over it.
  const onTop = () => page.getByRole('menu', { name: 'This point' }).evaluate((menu) =>
    [...menu.querySelectorAll('[role="menuitem"]')].every((row) => {
      const box = row.getBoundingClientRect();
      return row.contains(document.elementFromPoint(box.left + box.width / 2, box.top + box.height / 2));
    }));
  const stage = await page.locator('.compare-stage').boundingBox();

  // Opened on A just left of the divider, the menu crosses into B's half.
  await page.getByRole('button', { name: 'Swipe', exact: true }).click();
  const divider = await page.getByRole('slider', { name: 'Swipe divider on imagery' }).boundingBox();
  await page.mouse.click(divider.x - 40, stage.y + stage.height / 2, { button: 'right' });
  await expect(page.getByRole('menu', { name: 'This point' })).toBeVisible();
  expect(await onTop()).toBe(true);
  await page.keyboard.press('Escape');
  await expect(page.getByRole('menu', { name: 'This point' })).toHaveCount(0);

  // Opened in Blink, it holds through both pictures.
  await page.getByRole('button', { name: 'Blink', exact: true }).click();
  await page.mouse.click(stage.x + stage.width / 2, stage.y + stage.height / 2, { button: 'right' });
  const shown = page.locator('.surface-shell.secondary');
  for (const hidden of [true, false]) {
    await expect.poll(() => shown.evaluate((shell) => shell.classList.contains('blink-hidden'))).toBe(hidden);
    expect(await onTop()).toBe(true);
  }
  expect(errors).toEqual([]);
});

test('takes the whole screen with both maps, and gives it up to the tab it hands over to', async ({ page }) => {
  const { errors } = await openCompare(page);
  const held = () => page.evaluate(() => document.fullscreenElement?.classList.contains('compare-tool') ?? false);
  const stage = page.locator('.compare-stage');
  const before = await stage.boundingBox();
  await page.getByRole('button', { name: 'Full screen', exact: true }).click();
  await expect.poll(held).toBe(true);
  await expect.poll(async () => (await stage.boundingBox()).height).toBeGreaterThan(before.height);
  // both maps were told: each draws across the whole of its new box
  await expect.poll(() => page.locator('.compare-stage .map').evaluateAll((maps) => maps.map((map) =>
    Math.abs(map.querySelector('canvas').getBoundingClientRect().width - map.getBoundingClientRect().width) < 2)))
    .toEqual([true, true]);

  // the header came along, and a dialog opened from it is painted over the screen
  await page.getByRole('button', { name: 'Open', exact: true }).click();
  await expect(page.getByRole('dialog', { name: 'Open comparison' })).toBeVisible();
  await page.getByRole('dialog', { name: 'Open comparison' }).getByRole('button', { name: 'Close' }).click();
  expect(await held()).toBe(true);

  // the ground and the zoom reached in full screen are the ones the window gets back
  const map = page.locator('.surface-shell.primary .map');
  const box = await map.boundingBox();
  await page.mouse.move(box.x + box.width / 2, box.y + box.height / 2);
  await page.mouse.wheel(0, -120);
  await expect(page.locator('.camera-readout')).toHaveText('z17.0');
  await page.mouse.down();
  await page.mouse.move(box.x + box.width / 2 - 150, box.y + box.height / 2 - 60, { steps: 8 });
  await page.mouse.up();
  const there = await restingCamera(page, map);
  await page.getByRole('button', { name: 'Exit full screen', exact: true }).click();
  await expect.poll(held).toBe(false);
  const back = await restingCamera(page, map);
  expect(back.lat).toBeCloseTo(there.lat, 4);
  expect(back.lon).toBeCloseTo(there.lon, 4);
  expect(back.span / there.span).toBeCloseTo(1, 1);
  await expect(page.locator('.camera-readout')).toHaveText('z17.0');

  // Open in… another tab leaves the screen on the way, and that tab opens at this zoom
  await page.getByRole('button', { name: 'Full screen', exact: true }).click();
  await expect.poll(held).toBe(true);
  const full = await map.boundingBox();
  await page.mouse.click(full.x + full.width / 2, full.y + full.height / 2, { button: 'right' });
  await page.getByRole('menu', { name: 'This point' }).getByRole('menuitem', { name: /^Open in/ }).click();
  await page.getByRole('menu', { name: 'Open this point in' }).getByRole('menuitem', { name: 'Satellite', exact: true }).click();
  await expect.poll(() => page.evaluate(() => Boolean(document.fullscreenElement))).toBe(false);
  await expect(page.locator('.tabstrip .tab-btn.active')).toHaveText('Satellite');
  await expect(page.locator('.tool-host:not(.hidden) .hud-coords')).toContainText('z17');
  expect(errors).toEqual([]);
});

/**
 * The case's own layers: one imported, one drawn in the case. Each is an area
 * over the whole view, hatched with red lines close enough to paint most of it
 * in a colour no fixture tile has: a faint tint alone would pass under
 * Difference's threshold and prove nothing about what it reads.
 */
async function routeCaseLayers(page) {
  const stamp = '2026-09-20T10:00:00Z';
  const layer = (name, title, extra = {}) => ({
    name, title, source: { kind: 'file', format: 'geojson', filename: `${name}.geojson` }, hidden: [], period: null,
    refresh: {}, features: 1, categories: [{ name, count: 1, colour: '#e04040' }], bbox: [2.2, 48.8, 2.4, 48.9],
    format: 'geojson', icons: 0, sha256: 'a'.repeat(64), bytes: 256, fetched_at: stamp, checked_at: stamp,
    stale: false, created_at: stamp, updated_at: stamp, spec: `.layers/${name}/layer.json`, ...extra,
  });
  const properties = (name, index) => ({ name, category: name, colour: '#e04040', index });
  const hatching = Array.from({ length: 600 }, (_, index) => {
    const lat = 48.85 + index * 0.00003;
    return { type: 'Feature', geometry: { type: 'LineString', coordinates: [[2.27, lat], [2.32, lat]] },
      properties: properties(`line ${index}`, index + 1) };
  });
  const area = (name) => ({ type: 'FeatureCollection', features: [{ type: 'Feature',
    geometry: { type: 'Polygon', coordinates: [[[2.2, 48.8], [2.4, 48.8], [2.4, 48.9], [2.2, 48.9], [2.2, 48.8]]] },
    properties: properties(name, 0) }, ...hatching] });
  await page.route(`**/api/cases/${CASE_ID}/map-layers`, (route) =>
    route.request().method() === 'GET'
      ? route.fulfill({ json: [layer('front', 'Front lines'), layer('mine', 'My sites', { editable: true })] })
      : route.fallback()
  );
  await page.route(`**/api/cases/${CASE_ID}/map-layers/*/data`, (route) =>
    route.fulfill({ json: area(new URL(route.request().url()).pathname.split('/').at(-2)) })
  );
}

/** The middle of each map, clear of its card, its buttons and its credits,
 *  which name the layers drawn there and so change with them. */
async function mapMiddle(page, index) {
  const box = await page.locator('.compare-stage .map').nth(index).boundingBox();
  return page.screenshot({
    clip: { x: box.x + box.width * 0.3, y: box.y + box.height * 0.3, width: box.width * 0.4, height: box.height * 0.4 },
  });
}

test('the Layers switcher moves the whole list onto A, B or both, the case’s own layers with it', async ({ page }) => {
  const { errors } = await openCompare(page, 'Esri World Imagery', { routes: () => routeCaseLayers(page) });
  await expect(page.locator('.compare-stage .map')).toHaveCount(2);
  const picture = (index) => mapMiddle(page, index);
  const bare = [await picture(0), await picture(1)];
  const drawn = async (index) => !(await picture(index)).equals(bare[index]);

  // the menu lies over A, so each picture is taken with it closed
  const menu = page.getByRole('dialog', { name: 'Layers' });
  const sides = menu.getByRole('group', { name: 'Which map draws the layers' });
  const inMenu = async (act) => {
    await page.locator('.layer-menu > button').click();
    await act();
    await page.keyboard.press('Escape');
    await expect(menu).toHaveCount(0);
  };

  await inMenu(async () => {
    // the case's own layers sit under the Map's two headings
    await expect(menu.getByRole('region', { name: 'My layers' }).getByRole('button', { name: 'My sites', exact: true })).toBeVisible();
    await expect(menu.getByRole('region', { name: 'Added layers' }).getByRole('button', { name: 'Front lines', exact: true })).toBeVisible();
    await expect(sides.getByRole('button', { name: 'AB', exact: true })).toHaveAttribute('aria-pressed', 'true');
    await menu.getByRole('button', { name: 'Front lines', exact: true }).click();
  });
  await expect.poll(() => drawn(0)).toBe(true);
  await expect.poll(() => drawn(1)).toBe(true);

  // on B, the list leaves A and stays on B
  await inMenu(async () => {
    await sides.getByRole('button', { name: 'B', exact: true }).click();
    await expect(menu.getByRole('button', { name: 'Front lines', exact: true })).toHaveAttribute('aria-pressed', 'true');
  });
  await expect.poll(() => drawn(0)).toBe(false);
  await expect.poll(() => drawn(1)).toBe(true);

  // and on A, the other way round
  await inMenu(() => sides.getByRole('button', { name: 'A', exact: true }).click());
  await expect.poll(() => drawn(1)).toBe(false);
  await expect.poll(() => drawn(0)).toBe(true);
  expect(errors).toEqual([]);
});

test('Difference reads the pictures without the layers, so one may stay on A alone', async ({ page }) => {
  // the same fixture picture on both sides: nothing to highlight but a layer
  const { errors } = await openCompare(page, 'Esri Wayback', { routes: () => routeCaseLayers(page) });
  const bare = await mapMiddle(page, 0);
  const menu = page.getByRole('dialog', { name: 'Layers' });
  await page.locator('.layer-menu > button').click();
  await menu.getByRole('button', { name: 'Front lines', exact: true }).click();
  await menu.getByRole('group', { name: 'Which map draws the layers' }).getByRole('button', { name: 'A', exact: true }).click();
  await page.keyboard.press('Escape');
  await expect.poll(async () => !(await mapMiddle(page, 0)).equals(bare)).toBe(true);

  await page.getByRole('button', { name: 'Difference', exact: true }).click();
  const legend = page.locator('.change-legend');
  await expect(legend).toContainText('highlighted', { timeout: 20000 });
  await expect(legend.locator('.warn')).toHaveCount(0);
  // read with the area over A, the whole view would have lit up
  const share = Number((await legend.locator('em').textContent()).match(/(\d+)%/)[1]);
  expect(share).toBeLessThan(5);
  // the highlights lie under the map's zoom buttons: made hittable for a moment,
  // the mask still loses the point to the button
  const zoomIn = await page.locator('.surface-shell.primary .maplibregl-ctrl-zoom-in').boundingBox();
  const onTop = await page.evaluate(({ x, y }) => {
    const mask = document.querySelector('.surface-shell.primary .change-map');
    mask.style.pointerEvents = 'auto';
    const top = document.elementFromPoint(x, y);
    mask.style.pointerEvents = '';
    return top?.closest('.maplibregl-ctrl-zoom-in') ? 'zoom in' : top?.className;
  }, { x: zoomIn.x + zoomIn.width / 2, y: zoomIn.y + zoomIn.height / 2 });
  expect(onTop).toBe('zoom in');
  // and the area is back on A once the picture is taken
  await page.getByRole('button', { name: 'Difference', exact: true }).click();
  await expect(legend).toHaveCount(0);
  await expect.poll(async () => !(await mapMiddle(page, 0)).equals(bare)).toBe(true);
  expect(errors).toEqual([]);
});

test('side by side, the pointer over one map is echoed as a cross on the other', async ({ page }) => {
  const { errors } = await openCompare(page);
  const shellA = page.locator('.surface-shell.primary');
  const shellB = page.locator('.surface-shell.secondary');
  const boxA = await shellA.boundingBox();
  const boxB = await shellB.boundingBox();
  await page.mouse.move(boxA.x + boxA.width / 2 + 40, boxA.y + boxA.height / 2 - 30);
  const cross = shellB.locator('.linked-cursor');
  await expect(cross).toBeVisible();
  // Same camera, same pane size: the same offset from B's centre.
  const at = await cross.boundingBox();
  expect(Math.abs(at.x + at.width / 2 - (boxB.x + boxB.width / 2 + 40))).toBeLessThan(3);
  expect(Math.abs(at.y + at.height / 2 - (boxB.y + boxB.height / 2 - 30))).toBeLessThan(3);
  await expect(shellA.locator('.linked-cursor')).toHaveCount(0);
  // And the other way round.
  await page.mouse.move(boxB.x + boxB.width / 2, boxB.y + boxB.height / 2);
  await expect(shellA.locator('.linked-cursor')).toBeVisible();
  await expect(cross).toHaveCount(0);
  // Overlaid, one pointer already sits on both pictures.
  await page.getByRole('button', { name: 'Swipe', exact: true }).click();
  await page.mouse.move(boxA.x + 60, boxA.y + boxA.height / 2);
  await expect(page.locator('.linked-cursor')).toHaveCount(0);
  expect(errors).toEqual([]);
});
