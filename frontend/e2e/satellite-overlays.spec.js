import { test, expect } from '@playwright/test';
import { awaitMapReady, installAppFixture, mapPicture, repainted } from './app.fixture.js';

/**
 * What the tool draws on the map, driven in a real browser.
 *
 * These paths had no browser coverage: the grid, the sky arc and the movable pin
 * were only ever asserted as strings in the source. They are also the paths that
 * a change of map engine rewrites, so this is the net that has to hold across
 * one — nothing here names the engine, only what an analyst can see and press.
 */

const tools = (page) => page.getByRole('button', { name: 'Grid Search' });

async function openGrid(page) {
  const fixture = await installAppFixture(page);
  await page.goto('/#satellite');
  await awaitMapReady(page);
  await tools(page).click();
  await expect(page.getByRole('button', { name: 'Box' })).toBeVisible();
  // the view opens at z16, where a dragged box is under one default 500 m cell
  await page.getByTitle('Cell size in metres for the next grid').fill('50');
  return fixture;
}

/**
 * Drag a box over the middle of the map, and wait for the lattice to appear.
 *
 * The cells are declared in one tick and painted a frame later — the engine
 * builds a layer's features off the main thread — so a click fired in the same
 * tick can land before there is anything under it to hit. An analyst never
 * moves that fast; a spec does.
 *
 * It starts clear of the map's top-left corner on purpose: the rail is a
 * column, so the armed tool's panel opens beside it over roughly the first
 * 280 px, and a drag begun under the panel never reaches the map at all.
 */
async function dragBox(page, from = [300, 130], to = [580, 330]) {
  const bare = await mapPicture(page);
  const box = await page.locator('.map').boundingBox();
  await page.mouse.move(box.x + from[0], box.y + from[1]);
  await page.mouse.down();
  await page.mouse.move(box.x + to[0], box.y + to[1], { steps: 8 });
  await page.mouse.up();
  await expect.poll(async () => repainted(bare, await mapPicture(page))).toBe(true);
}

const coverage = (page) => page.locator('.grid-cov-text');

test('draws a grid over a dragged area and counts its cells', async ({ page }) => {
  await openGrid(page);
  await page.getByRole('button', { name: 'Box' }).click();
  await expect(page.getByText('Drag a box on the map. Esc to cancel.')).toBeVisible();

  await dragBox(page);

  // the lattice is painted on a canvas, so what says it exists is its own count
  await expect(coverage(page)).toBeVisible();
  const total = Number((await coverage(page).innerText()).split('/')[1].split(' ')[0]);
  expect(total).toBeGreaterThan(1);
  await expect(coverage(page)).toContainText('0/');
  await expect(coverage(page)).toContainText('· 0%');
});

test('marks a cell where it was clicked, and files that mark', async ({ page }) => {
  const fixture = await openGrid(page);
  await page.getByRole('button', { name: 'Box' }).click();
  await dragBox(page);
  await expect(coverage(page)).toContainText('0/');

  const box = await page.locator('.map').boundingBox();
  await page.mouse.click(box.x + 360, box.y + 200);

  // one cell cleared: the click reached the shape on the canvas, and only it
  await expect(coverage(page)).toContainText('1/');
  await expect.poll(() => {
    const last = fixture.gridWrites.at(-1);
    return Object.values(last?.spec?.statuses ?? {});
  }).toEqual(['cleared']);
});

test('flags a cell on a right-click without cycling it', async ({ page }) => {
  const fixture = await openGrid(page);
  await page.getByRole('button', { name: 'Box' }).click();
  await dragBox(page);

  const box = await page.locator('.map').boundingBox();
  await page.mouse.click(box.x + 360, box.y + 200, { button: 'right' });

  await expect(coverage(page)).toContainText('flagged');
  await expect.poll(() => {
    const last = fixture.gridWrites.at(-1);
    return Object.values(last?.spec?.statuses ?? {});
  }).toEqual(['flagged']);
});

test('sweeps with the keyboard, cell after cell', async ({ page }) => {
  await openGrid(page);
  await page.getByRole('button', { name: 'Box' }).click();
  await dragBox(page);
  await page.getByRole('button', { name: 'Review' }).click();
  await expect(page.getByText('clear · F flag · S skip')).toBeVisible();

  await page.keyboard.press('c');
  await expect(coverage(page)).toContainText('1/');
  await page.keyboard.press('f');
  await expect(coverage(page)).toContainText('2/');
  await expect(coverage(page)).toContainText('1 flagged');
  await page.keyboard.press('Escape');
  await expect(page.getByText('clear · F flag · S skip')).toHaveCount(0);
});

test('hides the grid without closing it, then brings it back', async ({ page }) => {
  await openGrid(page);
  await page.getByRole('button', { name: 'Box' }).click();
  await dragBox(page); // which does not return until the lattice is on screen
  const drawn = await mapPicture(page);

  await page.getByRole('button', { name: 'Hide grid' }).click();
  // the lattice is gone from the imagery, and the grid is still open behind it
  const hidden = await mapPicture(page);
  expect(repainted(drawn, hidden)).toBe(true);
  await expect(coverage(page)).toBeVisible();

  await page.getByRole('button', { name: 'Show grid' }).click();
  expect(repainted(hidden, await mapPicture(page))).toBe(true);
});

test('reshapes the area from its corner handles', async ({ page }) => {
  await openGrid(page);
  await page.getByRole('button', { name: 'Box' }).click();
  await dragBox(page);
  const before = Number((await coverage(page).innerText()).split('/')[1].split(' ')[0]);

  await page.getByRole('button', { name: 'Edit area' }).click();
  await expect(page.getByText('Drag the corners to reshape.')).toBeVisible();
  const handles = page.locator('.grid-handle');
  await expect(handles).toHaveCount(4);

  const handle = await handles.first().boundingBox();
  await page.mouse.move(handle.x + handle.width / 2, handle.y + handle.height / 2);
  await page.mouse.down();
  await page.mouse.move(handle.x + 140, handle.y - 120, { steps: 8 });
  await page.mouse.up();

  // the area really changed size, so the lattice was rebuilt over it
  await expect
    .poll(async () => Number((await coverage(page).innerText()).split('/')[1].split(' ')[0]))
    .not.toBe(before);
  await expect(handles).toHaveCount(4); // and the handles snapped to the new box
});

test('places a polygon area point by point', async ({ page }) => {
  await openGrid(page);
  await page.getByRole('button', { name: 'Polygon' }).click();
  const box = await page.locator('.map').boundingBox();
  // clear of the grid panel, which covers the top-left of the map
  for (const [x, y] of [[420, 200], [620, 240], [520, 420]]) {
    await page.mouse.click(box.x + x, box.y + y);
  }
  await expect(page.getByText('Click to add points· 3')).toBeVisible();
  await expect(page.locator('.grid-handle')).toHaveCount(3);

  await page.getByRole('button', { name: 'Confirm' }).click();
  await expect(coverage(page)).toBeVisible();
  await expect(page.locator('.grid-handle')).toHaveCount(0);
});

test('draws the sun and moon arcs for an anchored point, and scrubs the hour', async ({ page }) => {
  const fixture = await installAppFixture(page);
  await page.goto('/#satellite');
  await awaitMapReady(page);
  const bare = await mapPicture(page);
  await page.getByRole('button', { name: 'Sun and moon' }).click();

  // the day is asked for, then asked again once it comes back named
  await expect.poll(() => fixture.skyQueries.length).toBe(2);
  const marks = page.locator('.sky-body');
  await expect(marks).toHaveCount(1); // the sun is up at midday, the moon is not
  // the arcs, the hour ticks and the two rays are painted on the map itself
  expect(repainted(bare, await mapPicture(page))).toBe(true);

  const before = await marks.first().getAttribute('style');
  const slider = page.getByRole('slider', { name: 'Time of day' });
  await slider.focus();
  for (let i = 0; i < 6; i += 1) await page.keyboard.press('ArrowRight');

  // the mark rode along its ray without asking the backend again
  await expect.poll(async () => (await marks.first().getAttribute('style')) !== before).toBe(true);
  expect(fixture.skyQueries).toHaveLength(2);
});

test('reads a shadow only when asked: the hour it was cast, how tall, and the slider on it', async ({ page }) => {
  const fixture = await installAppFixture(page);
  const asked = [];
  await page.route('**/api/geo/shadow?**', async (route) => {
    const query = Object.fromEntries(new URL(route.request().url()).searchParams);
    asked.push(query);
    await route.fulfill({
      json: {
        date: query.date, zone: 'Europe/Zurich', sun_azimuth: 270,
        moments: [{ local: `${query.date}T17:40:00+02:00`, utc: `${query.date}T15:40:00Z`, abbreviation: 'CEST', sun_azimuth: 270, sun_altitude: 30, height_m: 23.4 }],
      },
    });
  });
  await page.goto('/#satellite');
  await awaitMapReady(page);
  await page.getByRole('button', { name: 'Sun and moon' }).click();
  await expect.poll(() => fixture.skyQueries.length).toBe(2);
  const slider = page.getByRole('slider', { name: 'Time of day' });
  const before = await slider.inputValue();
  // a click on the map does nothing new until the shadow is asked for
  const box = await page.locator('.map').boundingBox();
  await page.mouse.click(box.x + 760, box.y + 300);
  expect(asked).toHaveLength(0);
  await expect(page.locator('.sun-panel .shadow')).toHaveText('Read a shadow');

  await page.getByRole('button', { name: 'Read a shadow' }).click();
  await expect(page.locator('.sun-panel .tracing')).toContainText('Click the foot of what casts it');
  await page.mouse.click(box.x + 760, box.y + 300);
  await expect(page.locator('.sun-panel .tracing')).toContainText('Click the tip of its shadow');
  await page.mouse.move(box.x + 700, box.y + 300, { steps: 4 });
  await page.mouse.click(box.x + 680, box.y + 300);

  const hour = page.locator('.sun-panel .moment');
  await expect(hour).toContainText('17:40 CEST');
  await expect(hour).toContainText('about 23 m tall');
  expect(Number(asked.at(-1).bearing)).toBeGreaterThan(260);
  expect(asked.at(-1).date).toBe(fixture.skyQueries.at(-1).date || '2026-06-21');
  await expect(page.locator('.measure-word.use')).toHaveText('≈ 23 m tall');
  // the slider went to the sample nearest that hour (the fixture's day is read on the hour); moved away, the hour pressed puts it back
  await expect(slider).toHaveValue('18');
  expect(before).not.toBe('18');
  await slider.fill('3');
  await hour.click();
  await expect(slider).toHaveValue('18');

  // the tip taken and dragged: it follows the hand all the way, and is read again where it lands
  const tip = page.locator('.path-handle[title="Drag to move the tip of the shadow"]');
  const from = await tip.boundingBox();
  await page.mouse.move(from.x + from.width / 2, from.y + from.height / 2, { steps: 3 });
  await page.mouse.down();
  await page.mouse.move(box.x + 680, box.y + 380, { steps: 10 });
  await page.mouse.up();
  // read again where it lands, and drawn again with the answer: the tip read where it rests
  await expect.poll(async () => (await tip.boundingBox({ timeout: 2_000 }).catch(() => null))?.y ?? -Infinity).toBeGreaterThan(from.y + 60);
  await expect.poll(() => asked.length).toBe(2);
  expect(Number(asked.at(-1).bearing)).toBeLessThan(260);

  // taken off, the panel offers it again and the map forgets it
  await page.getByRole('button', { name: 'Remove the shadow' }).click();
  await expect(page.locator('.measure-word.use')).toHaveCount(0);
  await expect(page.locator('.sun-panel .shadow')).toHaveText('Read a shadow');
});

test('a shadow takes the sun to its foot and reads by the hand; one no hour casts is read the other way round', async ({ page }) => {
  const fixture = await installAppFixture(page);
  const asked = [];
  // that day's shadows fall west: drawn east, no hour casts one
  await page.route('**/api/geo/shadow?**', async (route) => {
    const query = Object.fromEntries(new URL(route.request().url()).searchParams);
    asked.push(query);
    const sun = (Number(query.bearing) + 180) % 360;
    const west = Number(query.bearing) > 180;
    await route.fulfill({
      json: {
        date: query.date, zone: 'Europe/Zurich', sun_azimuth: sun,
        falls: { from: 200, to: 340, middle: 270, whole: false },
        moments: west ? [{ local: `${query.date}T07:10:00+02:00`, utc: `${query.date}T05:10:00Z`, abbreviation: 'CEST', sun_azimuth: sun, sun_altitude: 20, height_m: 12 }] : [],
      },
    });
  });
  await page.goto('/#satellite');
  await awaitMapReady(page);
  await page.getByRole('button', { name: 'Sun and moon' }).click();
  await expect.poll(() => fixture.skyQueries.length).toBe(2);
  const box = await page.locator('.map').boundingBox();
  const anchor = page.locator('.sun-panel .anchor .mono');
  const planted = await anchor.textContent();

  await page.getByRole('button', { name: 'Read a shadow' }).click();
  await page.mouse.click(box.x + 600, box.y + 300);
  // the sun's path is drawn from the foot now
  await expect(anchor).not.toHaveText(planted);
  // aimed west, the hand reads the hour off the day's curve, and nothing is asked yet
  await page.mouse.move(box.x + 560, box.y + 300, { steps: 3 });
  await page.mouse.move(box.x + 520, box.y + 300, { steps: 3 });
  await expect(page.locator('.shadow-aim')).toContainText('06:00 · ≈');
  await expect(page.locator('.path-handle.shadow-tip.live')).toHaveCount(1);
  expect(asked).toHaveLength(0);

  // put down east instead: no hour, the way that day's shadows fall, and a way out
  await page.mouse.move(box.x + 680, box.y + 300, { steps: 4 });
  await page.mouse.click(box.x + 680, box.y + 300);
  const panel = page.locator('.sun-panel .shadow');
  await expect(panel).toContainText('No hour of');
  await expect(panel).toContainText('That day, shadows fall between 200° and 340°, through west.');
  await expect(page.locator('.shadow-aim')).toHaveCount(0);
  await expect(page.locator('.path-handle.shadow-tip:not(.live)')).toHaveCount(1);
  await page.getByRole('button', { name: 'Swap the ends' }).click();
  await expect(page.locator('.sun-panel .moment')).toContainText('07:10 CEST');
  expect(Number(asked.at(-1).bearing)).toBeGreaterThan(260);
});

test('drops the sky layer when the mode closes', async ({ page }) => {
  await installAppFixture(page);
  await page.goto('/#satellite');
  await awaitMapReady(page);
  await page.getByRole('button', { name: 'Sun and moon' }).click();
  await expect(page.locator('.sky-body')).toHaveCount(1);
  const drawn = await mapPicture(page);

  await page.getByRole('button', { name: 'Sun and moon' }).click();
  await expect(page.locator('.sky-body')).toHaveCount(0);
  // and the arcs went with the mark, off the map's own picture
  expect(repainted(drawn, await mapPicture(page))).toBe(true);
});

test('carries the coordinates on a dragged pin, and drops it on exit', async ({ page }) => {
  await installAppFixture(page);
  await page.goto('/#satellite');
  await awaitMapReady(page);

  // both answers are behind the one square in the strip: what marks the point,
  // and whether the point is the centre or a pin you drop
  await page.getByRole('button', { name: 'Marker' }).click();
  await page.getByRole('radio', { name: 'Pin', exact: true }).click();
  await page.getByRole('radio', { name: 'Dropped' }).click();
  const pin = page.locator('.sat-marker');
  await expect(pin).toHaveCount(1);

  const readout = page.locator('.hud-coords');
  const before = await readout.innerText();
  const at = await pin.boundingBox();
  await page.mouse.move(at.x + at.width / 2, at.y + at.height / 2);
  await page.mouse.down();
  await page.mouse.move(at.x + 120, at.y + 90, { steps: 8 });
  await page.mouse.up();

  // the readout is what a capture files, so it follows the pin, not the centre
  await expect.poll(async () => (await readout.innerText()) !== before).toBe(true);

  // dragging on the map closed the menu, which is what a click anywhere else does
  await page.getByRole('button', { name: 'Marker' }).click();
  await page.getByRole('radio', { name: 'Centre' }).click();
  await expect(pin).toHaveCount(0);
});

test('asks the free imagery’s tiles many at a time, a handful of requests for a screen', async ({ page }) => {
  // one at a time, each tile waited for one of the six connections the browser keeps to the app
  await installAppFixture(page);
  const asked = [];
  page.on('request', (request) => {
    const { pathname } = new URL(request.url());
    if (pathname.startsWith('/api/tiles/')) asked.push(pathname);
  });
  await page.goto('/#satellite?ll=46.6,7.9&z=13&p=esri-world-imagery');
  await awaitMapReady(page);
  await expect.poll(() => asked.length).toBeGreaterThan(0);
  await page.waitForTimeout(500);
  expect(asked.every((path) => path === '/api/tiles/batch/esri-world-imagery')).toBe(true);
  expect(asked.length).toBeLessThanOrEqual(8);
});

test('lays the railways over the imagery, and lifts them off again', async ({ page }) => {
  // The toggle sat on the tool while the layer never heard about it: the effect
  // that carries it down read the map first, and while the map was still being
  // built the switch it was watching was never read at all.
  const fixture = await installAppFixture(page);
  const imagery = [];
  page.on('request', (request) => {
    if (request.url().includes('/api/tiles/')) imagery.push(request.url());
  });
  await page.goto('/#satellite');
  await awaitMapReady(page);
  // the railways are a layer, listed with the others in the panel on the right
  const rails = page.getByLabel('Railways', { exact: true });

  expect(fixture.railTiles).toEqual([]);
  await rails.click();
  await expect.poll(() => fixture.railTiles.length).toBeGreaterThan(0);

  // off again, and a pan proves it: the imagery is still being fetched and the
  // railways are not
  await rails.click();
  const laid = fixture.railTiles.length;
  const painted = imagery.length;
  const box = await page.locator('.map').boundingBox();
  await page.mouse.move(box.x + 400, box.y + 300);
  await page.mouse.down();
  await page.mouse.move(box.x + 120, box.y + 120, { steps: 8 });
  await page.mouse.up();
  await expect.poll(() => imagery.length).toBeGreaterThan(painted);
  expect(fixture.railTiles.length).toBe(laid);
});

/**
 * The map's picture without its bottom edge, where the credit line sits. A
 * layer switched on adds its credit there, which changes the picture whether
 * or not the layer drew anything.
 */
async function groundPicture(page) {
  await expect(page.locator('.map[data-map-ready="true"]')).toBeVisible();
  const box = await page.locator('.map').boundingBox();
  return page.screenshot({ clip: { ...box, height: box.height - 60 } });
}

/** The ground once it has stopped changing: every tile in, every fade done. */
async function settledGround(page) {
  let last = await groundPicture(page);
  await expect.poll(async () => {
    const next = await groundPicture(page);
    const still = next.equals(last);
    last = next;
    return still;
  }).toBe(true);
  return last;
}

test('writes the village names over the imagery at the switch, and lifts them at the next', async ({ page }) => {
  const fixture = await installAppFixture(page, { placeNames: 'Qushayhi' });
  await page.goto('/#satellite');
  await awaitMapReady(page);
  // off from the start, unlike Borders
  const bare = await settledGround(page);

  const names = page.getByLabel('Place names', { exact: true });
  await names.click();
  // the tiles are found through the TileJSON, which names the current build
  await expect.poll(() => fixture.placeNameTiles.some((url) => url.endsWith('.pbf'))).toBe(true);
  expect(fixture.placeNameTiles[0]).toBe('https://tiles.openfreemap.org/planet');
  await expect(page.getByText(/OpenFreeMap © OpenMapTiles/)).toBeVisible();
  await expect.poll(async () => repainted(bare, await groundPicture(page))).toBe(true);
  await names.click();
  await expect.poll(async () => repainted(bare, await groundPicture(page))).toBe(false);
});
