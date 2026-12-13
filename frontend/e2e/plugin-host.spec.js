import { test, expect } from '@playwright/test';
import { awaitMapReady, CASE_ID, installAppFixture } from './app.fixture.js';

/**
 * What a plugin puts on screen through its host, with a real module the tab imports, its
 * panel in a shadow root. A file it opens in the Media viewer (`host.show`) lies under
 * its panel, which is read, typed in and pressed with the file beside it; its marks
 * (`host.map.mark`) stand on every map tab, the same size at every zoom.
 */
const PICTURE = `
  <svg xmlns="http://www.w3.org/2000/svg" width="1600" height="1000">
    <rect width="1600" height="1000" fill="#4f8f67"/>
  </svg>`;

const quai = {
  path: 'media/quai.jpg', filename: 'quai.jpg', title: 'Quay at dawn', kind: 'image', size: 128, sha256: '0'.repeat(64),
  source: { type: 'upload' }, thumbnail: null, thumb_state: 'none', enrich_state: 'ready', folder: '', notes: '',
};

const MODULE = `
  export function mount(host) {
    const panel = document.createElement('div');
    panel.className = 'chat';
    panel.style.cssText = 'position:fixed;right:24px;bottom:24px;width:320px;height:260px';
    panel.attachShadow({ mode: 'open' }).innerHTML =
      '<style>section{height:100%;box-sizing:border-box;padding:12px;background:#223;color:#fff}</style>' +
      '<section><input aria-label="Ask"><button>Send</button><output>0</output><p>The chat</p></section>';
    const said = panel.shadowRoot.querySelector('output');
    panel.shadowRoot.querySelector('button').onclick = () => (said.textContent = String(Number(said.textContent) + 1));
    host.root.append(panel);
    window.pluginHost = host;
  }
`;

async function withPlugin(page) {
  const fixture = await installAppFixture(page, {
    cases: [{ id: CASE_ID, name: 'Browser Test', scratch: false, entities: [], links: [], folders: [] }],
    media: [quai],
  });
  await page.route('**/api/plugins', (route) =>
    route.fulfill({
      json: {
        api_versions: [1],
        plugins: [{
          id: 'chat', name: 'Chat', version: '0.1.0', api: 1, description: '', source: 'folder',
          enabled: true, loaded: true, error: null, restart: false, ui: '/plugins/chat/0.1.0/ui/chat.js',
        }],
      },
    })
  );
  await page.route('**/plugins/chat/0.1.0/ui/chat.js*', (route) =>
    route.fulfill({ contentType: 'text/javascript', body: MODULE })
  );
  await page.route(`**/files/${CASE_ID}/${quai.path}`, (route) =>
    route.fulfill({ contentType: 'image/svg+xml', body: PICTURE })
  );
  await page.route(`**/api/cases/${CASE_ID}/media/item?*`, (route) => route.fulfill({ json: quai }));
  await page.route(`**/api/cases/${CASE_ID}/media/metadata`, (route) => route.fulfill({ json: [quai] }));
  return fixture;
}

const viewer = (page) => page.locator('.viewer');
const field = (page) => page.getByRole('textbox', { name: 'Ask' });
const send = (page) => page.locator('.chat').getByRole('button', { name: 'Send' });
const show = (page, target) => page.evaluate((asked) => window.pluginHost.show(asked), target);

/** What the pointer finds at the middle of the plugin's panel: the panel, the viewer or a
 *  confirmation over it, or nothing of the three. */
const onTop = (page) =>
  page.evaluate(() => {
    const box = document.querySelector('.chat').getBoundingClientRect();
    const found = document.elementFromPoint(box.left + box.width / 2, box.top + box.height / 2);
    return ['chat', 'viewer', 'overlay'].find((name) => found.closest(`.${name}`)) ?? null;
  });

test('the panel of the plugin that opened a file stays over it, pressed and typed in', async ({ page }) => {
  await withPlugin(page);
  await page.goto('/#overview');
  await expect(send(page)).toBeVisible();

  expect(await show(page, { view: 'media', path: quai.path })).toEqual({ shown: true });
  await expect(viewer(page).locator('img')).toBeVisible();
  expect(await onTop(page)).toBe('chat');

  // presses land in the panel, and close nothing as one beside the picture would
  await send(page).click();
  await page.locator('.chat').getByText('The chat').click();
  await expect(page.locator('.chat output')).toHaveText('1');
  await expect(viewer(page)).toBeVisible();

  // typed in its field, then on its button, where Space presses it
  await field(page).click();
  await page.keyboard.type('What is this quay?');
  await page.keyboard.press('ArrowLeft');
  await page.keyboard.press('Escape');
  await expect(field(page)).toHaveValue('What is this quay?');
  await expect(field(page)).toBeFocused();
  await send(page).focus();
  await page.keyboard.press('Space');
  await page.keyboard.press('Escape');
  await expect(page.locator('.chat output')).toHaveText('2');
  await expect(viewer(page)).toBeVisible();

  // the file itself still closes at a press beside it
  await viewer(page).click({ position: { x: 20, y: 200 } });
  await expect(viewer(page)).toHaveCount(0);
});

test('the next thing the plugin shows closes the file it opened', async ({ page }) => {
  await withPlugin(page);
  await page.goto('/#overview');
  await expect(send(page)).toBeVisible();

  await show(page, { view: 'media', path: quai.path });
  await expect(viewer(page)).toBeVisible();
  expect(await show(page, { view: 'satellite', lat: 48.85, lon: 2.29 })).toEqual({ shown: true });
  await expect(viewer(page)).toHaveCount(0);
  await expect(page).toHaveURL(/#satellite/);
  expect(await onTop(page)).toBe('chat');
  await page.goBack();
  await expect(page).toHaveURL(/#media/);
  await expect(viewer(page)).toHaveCount(0);

  await show(page, { view: 'media', path: quai.path });
  await expect(viewer(page)).toBeVisible();
  expect(await page.evaluate(() => window.pluginHost.spotlight({ anchor: 'start.goto', text: 'Type a place' }))).toEqual({ shown: true });
  await expect(viewer(page)).toHaveCount(0);
});

test('a file the analyst opened, and a confirmation, stay over the plugin', async ({ page }) => {
  await withPlugin(page);
  await page.goto('/#media');
  await expect(send(page)).toBeVisible();

  const card = page.locator('.media-card[data-path="media/quai.jpg"]');
  await card.locator('.thumb').click();
  await expect(viewer(page)).toBeVisible();
  expect(await onTop(page)).toBe('viewer');
  await page.keyboard.press('Escape');
  await expect(viewer(page)).toHaveCount(0);

  await card.hover();
  await card.getByTitle('Delete', { exact: true }).click();
  await expect(page.getByRole('alertdialog')).toBeVisible();
  expect(await onTop(page)).toBe('overlay');
});

test('its marks stand on the map through a zoom and on the next map tab, until it takes them off', async ({ page }) => {
  await withPlugin(page);
  await page.goto('/#overview');
  await expect(send(page)).toBeVisible();
  // laid before any map is open
  const laid = await page.evaluate(() => [
    window.pluginHost.map.mark({ id: 'quay', kind: 'point', lat: 48.85, lon: 2.29, label: 'Quay' }),
    window.pluginHost.map.mark({ id: 'crane', kind: 'ring', lat: 48.852, lon: 2.294 }),
    window.pluginHost.map.mark({ id: 'basin', kind: 'box', bbox: [48.847, 2.284, 48.8485, 2.288], label: 'Basin' }),
  ]);
  expect(laid).toEqual([true, true, true]);
  await show(page, { view: 'satellite', lat: 48.85, lon: 2.29, zoom: 15 });
  await awaitMapReady(page);

  const point = page.locator('.plugin-mark-point:visible');
  const ring = page.locator('.plugin-mark-ring:visible');
  const middle = async (mark) => {
    const box = await mark.boundingBox();
    return { x: box.x + box.width / 2, y: box.y + box.height / 2, width: box.width };
  };
  await expect(point).toHaveText('Quay');
  await expect(ring).toBeVisible();
  await expect(page.locator('.plugin-mark-corner')).toHaveText('Basin');
  const map = await page.locator('.map').boundingBox();
  const before = { point: await middle(point), ring: await middle(ring) };
  // the point asked for is the middle of the map, and its mark is on it
  expect(Math.abs(before.point.x - (map.x + map.width / 2))).toBeLessThan(2);
  expect(Math.abs(before.point.y - (map.y + map.height / 2))).toBeLessThan(2);

  // looked at on every frame of the zoom: there, and never another size
  await page.evaluate(() => {
    const seen = (window.seenWidths = new Set());
    const look = () => {
      for (const kind of ['point', 'ring']) {
        const mark = document.querySelector(`.plugin-mark-${kind}`);
        const box = mark?.getBoundingClientRect();
        seen.add(`${kind} ${box && getComputedStyle(mark).visibility === 'visible' ? Math.round(box.width) : 'gone'}`);
      }
      window.looking = requestAnimationFrame(look);
    };
    look();
  });
  await page.mouse.move(before.point.x, before.point.y);
  await page.mouse.wheel(0, -300);
  await expect.poll(async () => Math.abs((await middle(ring)).x - before.ring.x)).toBeGreaterThan(20);
  await page.waitForTimeout(800);
  expect(await page.evaluate(() => [...window.seenWidths].sort())).toEqual(['point 14', 'ring 34']);
  const after = { point: await middle(point), ring: await middle(ring) };
  expect(Math.abs(after.point.x - before.point.x)).toBeLessThan(3);
  expect(after.ring.x - after.point.x).toBeGreaterThan(before.ring.x - before.point.x);

  // the next map tab has them too
  await page.evaluate(() => window.pluginHost.go('landmarks'));
  await expect(page.getByRole('heading', { name: 'Landmarks' })).toBeVisible();
  await expect(point).toHaveText('Quay');
  await expect(ring).toBeVisible();
  expect(await page.evaluate(() => window.pluginHost.map.unmark('crane'))).toBe(true);
  await expect(page.locator('.plugin-mark-ring')).toHaveCount(0);
  expect(await page.evaluate(() => window.pluginHost.map.unmark())).toBe(true);
  await expect(page.locator('.plugin-mark')).toHaveCount(0);
});
