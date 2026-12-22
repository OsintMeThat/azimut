import { test, expect } from '@playwright/test';
import { CASE_ID, PANEL_PATH, installAppFixture } from './app.fixture.js';

/**
 * Importing geolocations in OSA. A `.osa.zip` dropped on Media opens its preview rather
 * than being filed; Import lands the event as leads to check on its picture's scene and
 * the analyst in Inspect on that scene, geolocated, the pill's list open on their
 * geolocation with their proof picture in plain sight, full size on a press. The To-do
 * says where it comes from. Dropping the same file again changes nothing.
 */

const EVENT = '4f1c0c2e-8a7b-4d2e-9c1a-2b3c4d5e6f70';
const PICTURE = '.inspect/panel.osa/0123456789abcdef.png';
// a 16px PNG standing for the proof picture their package carried
const PNG = Buffer.from(
  'iVBORw0KGgoAAAANSUhEUgAAABAAAAAQCAIAAACQkWg2AAAAQElEQVR42mNUMXdnIAUwMZAI' +
    'hrAGbUtSNEBUQ0jKnAS3F5egtiWSBri9aCqw24AmgdUqCGAhxiUoNuAxbKgkDQDARwagm0jS' +
    'UwAAAABJRU5ErkJggg==',
  'base64'
);

const LEADS = [
  { id: 'ld_1', n: 1, lat: 48.5123, lon: 35.0456, role: 'location', radius_m: 50, osa: { event: EVENT, key: 'location' }, theirs: true },
  { id: 'ld_2', n: 2, lat: 48.513, lon: 35.047, role: 'landmark', label: 'Water tower', osa: { event: EVENT, key: 'landmark:Water tower' }, theirs: true },
];

function row(outcome, reason = '') {
  return {
    id: EVENT, title: 'Strike on a depot', tool: 'ubi', authors: ['analyst_a'], refuted: false, graphic: false,
    outcome, ready: !reason, ticked: !reason, reason, leads: 2, pictures: 1,
    footage: { state: 'case', source: 's1', path: PANEL_PATH, kind: 'image', title: 'panel', links: [] },
  };
}

async function caseWithImport(page) {
  const fixture = await installAppFixture(page);
  const server = { landed: false, staged: 0, commits: [], discarded: [], started: [] };
  const scene = () => ({
    kind: 'draft', video: PANEL_PATH, id: 'sc_osa', start: null, end: null, label: 'Strike on a depot', state: 'todo',
    captures: [], abandoned: null, file_kind: 'image', footage: 1, order: 0,
    leads: LEADS, imported: [{ tool: 'ubi', authors: ['analyst_a'] }],
  });
  const state = { geolocating: null };
  const json = (route, body) => route.fulfill({ contentType: 'application/json', body: JSON.stringify(body) });
  const base = `/api/cases/${CASE_ID}`;
  await page.route('**/*', async (route) => {
    const request = route.request();
    const url = new URL(request.url());
    const path = url.pathname;
    const method = request.method();
    if (path === `${base}/osa-imports` && method === 'POST') {
      server.staged += 1;
      const events = [server.landed ? row('unchanged', 'Already imported') : row('new')];
      return json(route, {
        token: `t${server.staged}`,
        preview: {
          document: { name: 'feed.osa.zip', version: '0.5.0', newer: false, producer: { tool: 'ubi', version: '0.1' }, events: 1 },
          events,
        },
      });
    }
    const commit = new RegExp(`^${base}/osa-imports/([^/]+)/commit$`).exec(path);
    if (commit && method === 'POST') {
      server.commits.push(request.postDataJSON().events);
      server.landed = true;
      return json(route, { landed: [{ event: EVENT, outcome: 'new', video: PANEL_PATH, scene: 'sc_osa', leads: LEADS }], left: [] });
    }
    const staged = new RegExp(`^${base}/osa-imports/([^/]+)$`).exec(path);
    if (staged && method === 'DELETE') {
      server.discarded.push(staged[1]);
      return json(route, { discarded: true });
    }
    if (path === `${base}/scenes/queue`) {
      const files = server.landed ? [{ video: PANEL_PATH, title: 'panel', kind: 'image', scenes: [scene()] }] : [];
      return json(route, { files, geolocating: state.geolocating });
    }
    if (path === `${base}/todos`) return json(route, { revision: 0, lists: [{ id: 'default', name: 'Tasks', tasks: [] }] });
    if (path === `${base}/geolocating`) {
      if (method === 'PUT') {
        server.started.push(request.postDataJSON());
        state.geolocating = { ...scene(), file_title: 'panel', since: 'now' };
      }
      return json(route, { geolocating: state.geolocating });
    }
    // Inspect on the picture, its one scene the import made
    if (path === `${base}/inspect/probe`) return json(route, { kind: 'image', width: 640, height: 360 });
    if (path === `${base}/inspect/work` && method === 'GET') return json(route, { work: null });
    if (path === `${base}/inspect/work` && method === 'PUT') return json(route, { name: 'Work', title: 'Work' });
    if (path === `${base}/scenes` && method === 'GET') {
      return json(route, {
        video: PANEL_PATH, video_id: 'e_panel', used: {}, taken: [], collages: [],
        scenes: server.landed ? [scene()] : [], geolocating: state.geolocating,
      });
    }
    if (path === `${base}/geolocating/gathered`) {
      return json(route, {
        geolocating: state.geolocating, leads: LEADS, captures: [], frames: [], collages: [],
        picture: { path: PANEL_PATH, title: 'panel', thumb: null },
        osa: [{
          event: EVENT, title: 'Strike on a depot', tool: 'ubi', authors: [{ name: 'analyst_a' }], origin: '',
          confidence: 'certain', radius_m: 50, time: [{ value: '2026-03-14', role: 'occurred' }],
          text: 'The water tower and the rail spur match.', links: [], graphic: 'unknown',
          pictures: [{ at: 0, path: PICTURE, credit: '© Them' }],
        }],
      });
    }
    if (path === `/files/${CASE_ID}/${PICTURE}`) return route.fulfill({ contentType: 'image/png', body: PNG });
    return route.fallback();
  });
  return { fixture, server };
}

/** Drop a file on the Media Library, as one dragged from the desktop. */
async function dropFile(page, name) {
  await page.getByRole('region', { name: 'Media' }).evaluate((zone, file) => {
    const data = new DataTransfer();
    data.items.add(new File([new Uint8Array([80, 75, 3, 4])], file, { type: 'application/zip' }));
    for (const type of ['dragover', 'drop']) {
      zone.dispatchEvent(new DragEvent(type, { bubbles: true, cancelable: true, dataTransfer: data }));
    }
  }, name);
}

test('a dropped OSA package lands the analyst on its scene in Inspect, their proof picture in plain sight, and a second drop changes nothing', async ({ page }) => {
  const { fixture, server } = await caseWithImport(page);
  await page.setViewportSize({ width: 1500, height: 900 });
  await page.goto('/#media');
  await expect(page.getByRole('region', { name: 'Media' })).toBeVisible();

  await dropFile(page, 'feed.osa.zip');
  const dialog = page.getByTestId('osa-import');
  await expect(dialog).toContainText('feed.osa.zip · ubi 0.1 · 1 event');
  const event = dialog.getByTestId('osa-row');
  await expect(event).toContainText('From ubi · analyst_a');
  await expect(event).toContainText('In the case: panel');
  await expect(event).toContainText('New scene');
  await dialog.getByRole('button', { name: 'Import 1' }).click();
  await expect(dialog).toHaveCount(0);
  expect(server.commits).toEqual([[EVENT]]);
  expect(server.discarded).toEqual([]);

  // straight to its scene in Inspect, geolocated, with no toast to catch
  await expect(page).toHaveURL(/#inspect/);
  expect(server.started).toEqual([{ video: PANEL_PATH, draft: 'sc_osa' }]);
  await expect(page.locator('.geo-pill')).toContainText('Strike on a depot');
  await expect(page.locator('.toast', { hasText: 'to check' })).toHaveCount(0);

  // the pill's list open on what it brought: their leads outlined, their geolocation unfolded
  const list = page.getByTestId('gathered-panel');
  await expect(list).toContainText('location ± 50 m');
  await expect(list).toContainText('landmark · Water tower');
  await expect(list.locator('.num.hollow')).toHaveCount(2);
  const theirs = list.getByTestId('their-geolocation');
  await expect(theirs).toContainText('From ubi · analyst_a');
  await expect(theirs).toContainText('The water tower and the rail spur match.');
  // their file does not say whether its sources are graphic: their picture shows all the same
  await expect(theirs.getByTestId('their-graphic')).toHaveCount(0);
  const shot = theirs.getByRole('button', { name: 'Open their proof picture' });
  await expect(shot.locator('img')).toBeVisible();
  await shot.click();
  // Inspect's own pane is a .viewer too: the picture over it is what comes and goes
  const large = page.locator(`.viewer img[src$="${PICTURE.split('/').pop()}"]`);
  await expect(large).toBeVisible();
  await page.keyboard.press('Escape');
  await expect(large).toHaveCount(0);

  // the To-do says where its geolocation comes from
  const sidebar = page.locator('aside.sidebar');
  await sidebar.getByRole('tab', { name: /^To-do/ }).click();
  const group = sidebar.getByRole('region', { name: 'To geolocate' });
  await expect(group.getByTestId('scene-from')).toHaveText('From ubi · analyst_a');

  // the same file again: already imported, nothing to land, and closing leaves nothing staged
  await page.goto('/#media');
  await dropFile(page, 'feed.osa.zip');
  const again = page.getByTestId('osa-import');
  await expect(again.getByTestId('osa-row')).toContainText('Already imported');
  await expect(again.getByRole('button', { name: /^Import/ })).toBeDisabled();
  await again.getByRole('button', { name: 'Cancel' }).click();
  await expect.poll(() => server.discarded).toEqual(['t2']);
  expect(server.commits).toEqual([[EVENT]]);
  fixture.expectNoUnexpectedRequests();
});
