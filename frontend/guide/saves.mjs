/**
 * The pictures of *Save a case online*: the demo case saved to a drive's folder, brought back
 * by a second person's Azimut, changed by both and put together. The second Azimut is a real one
 * (`e2e/azimut.fixture.js`), on a workspace of its own that goes with it.
 */
import { spawnSync } from 'node:child_process';
import { mkdirSync, readFileSync } from 'node:fs';
import { join } from 'node:path';

import { disk, startAzimut } from '../e2e/azimut.fixture.js';
import { CAMERA, CAMERA_PLACE, IMAGERY } from './demo.mjs';
import { PHOTOS } from './photos.mjs';

/** The drives Settings shows in its picture, as the server says them (`engine/saves/places.py`). */
export const DRIVES = {
  places: [
    { id: 'google-drive', name: 'Google Drive', path: '~/Google Drive/My Drive/Azimut cases', found: true },
    { id: 'onedrive', name: 'OneDrive', path: '~/OneDrive/Azimut cases', found: true },
    { id: 'dropbox', name: 'Dropbox', path: '', found: false },
  ],
  chosen: { kind: 'folder', path: '~/OneDrive/Azimut cases', repo: '', name: 'OneDrive', where: '~/OneDrive/Azimut cases', ready: true, error: '' },
  me: 'Kestrel', remind: 3, folder_name: 'Azimut cases',
  github: { repo: '', token: { set: false, hint: '' } },
};

const PASSWORD = 'green bridge at noon';
/** The whole window, its bars included: the button stands in the top bar, and what it opens hangs from it. */
const WHOLE = { clip: '.shell', window: { width: 1200, height: 760 } };
/** The button and all that hangs from it, whatever a page frames of them, from the window's own corner. */
const HANGING = ['.topbar .brand', '[data-guide="saves.button"]', '[data-guide="saves.panel"]'];
/** The sentence of the running notes that each person words again. */
const SENTENCE = 'A cruise gangway stands on the near bank, below the camera.';

/** The drive both people share, and the second one's Azimut, from the first picture to the last. */
let drive = null;
let heron = null;

const seen = (page, selector) => page.locator(selector).filter({ visible: true }).first();
const panel = (page) => page.getByRole('dialog', { name: 'Saves online' });
const folder = () => join(drive.at, 'OneDrive', 'Azimut cases');

/** Choose the place and the name on the saves, as Settings does from the page. */
const choose = (page, me) =>
  page.evaluate(async ([path, name]) => {
    for (const [where, body] of [['place', { kind: 'folder', path }], ['preferences', { me: name }]]) {
      const answer = await fetch(`/api/saves/${where}`, { method: 'PUT', headers: { 'content-type': 'application/json' }, body: JSON.stringify(body) });
      if (!answer.ok) throw new Error(`${where}: ${await answer.text()}`);
    }
  }, [folder(), me]);

/** Ask one of the two servers, at the address of its page. */
const asking = (url) => async (method, path, body) => {
  const answer = await fetch(`${url}${path}`, { method, headers: body ? { 'content-type': 'application/json' } : {}, body: body && JSON.stringify(body) });
  if (!answer.ok) throw new Error(`${method} ${path}: ${await answer.text()}`);
  return answer.json();
};

/** Parts of the demo's own photos, each filed as a picture of its own: its name, its photo, its cut. */
async function file(url, caseId, pictures) {
  for (const [name, photo, cut] of pictures) {
    const made = join(drive.at, name);
    const { path } = PHOTOS.find((one) => one.path.endsWith(photo));
    const run = spawnSync('ffmpeg', ['-y', '-loglevel', 'error', '-i', path, '-vf', `crop=${cut}`, '-q:v', '3', made]);
    if (run.status !== 0) throw new Error(`ffmpeg could not cut ${name}`);
    const form = new FormData();
    form.append('file', new Blob([readFileSync(made)], { type: 'image/jpeg' }), name);
    const answer = await fetch(`${url}/api/cases/${caseId}/media/upload`, { method: 'POST', body: form });
    if (!answer.ok) throw new Error(`${name}: ${await answer.text()}`);
  }
}

/** What one person did meanwhile: the camera's place moved, a sentence of the notes worded again, a place found. */
async function work(url, caseId, { at, says, place }) {
  const ask = asking(url);
  const on = (path) => `/api/cases/${caseId}${path}`;
  const { items } = await ask('GET', on('/catalog/entities?type=place&limit=200'));
  const camera = items.find((one) => one.label === CAMERA_PLACE);
  await ask('PATCH', on(`/entities/${camera.id}`), { attrs: at });
  const { text } = await ask('GET', on('/notes'));
  if (!text.includes(SENTENCE)) throw new Error('the running notes no longer hold the sentence both people change');
  await ask('PUT', on('/notes'), { text: text.replace(SENTENCE, says) });
  await ask('POST', on('/entities'), { type: 'place', label: place.label, attrs: { lat: place.lat, lon: place.lon } });
}

/** Press Save in the open panel, or open it first, and see it done. */
async function save(page) {
  if (!(await panel(page).isVisible())) await seen(page, '[data-guide="saves.button"]').click();
  await panel(page).getByRole('button', { name: /^Save\b/ }).last().click();
  await panel(page).getByRole('heading', { name: 'Saved' }).waitFor({ timeout: 60_000 });
}

export const SAVES_STAGES = [
  {
    shot: 'saves-first',
    ...WHOLE,
    focus: HANGING,
    async run({ go, page }) {
      drive ??= disk();
      mkdirSync(folder(), { recursive: true });
      await go('overview');
      await choose(page, 'Kestrel');
      await go('overview');
      await seen(page, '[data-guide="saves.button"]').click();
      await panel(page).getByLabel('Password for this case').fill(PASSWORD);
      await panel(page).getByLabel('The same again').fill(PASSWORD);
      await seen(page, '[data-guide="saves.panel"] img').waitFor();
    },
  },
  {
    shot: 'saves',
    from: 'saves-first',
    after: false,
    ...WHOLE,
    focus: HANGING,
    async run({ page, demo }) {
      await save(page);
      await file(new URL(page.url()).origin, demo.caseId, [
        ['west_bank.jpg', 'bridge_channel.jpg', 'iw*0.55:ih*0.55:0:ih*0.4'],
        ['bridge_deck.jpg', 'channel_departure.jpg', 'iw*0.6:ih*0.6:iw*0.35:ih*0.1'],
        ['yard_rows.jpg', 'container_yard.jpg', 'iw*0.6:ih*0.6:iw*0.2:ih*0.35'],
      ]);
      await page.reload();
      await seen(page, '[data-guide="saves.button"]').click();
      await seen(page, '[data-guide="saves.panel"] img').waitFor({ timeout: 60_000 });
    },
  },
  {
    shot: 'saves-back',
    from: 'saves',
    after: false,
    ...WHOLE,
    focus: ['[role="dialog"]'],
    async run({ page }) {
      await save(page);
      if (!heron) {
        heron = await startAzimut(drive, 'heron', { pages: new URL(page.url()).origin });
        process.once('exit', () => heron?.stop());
      }
      await page.goto(heron.page);
      await choose(page, 'Heron');
      await page.getByRole('button', { name: 'Bring a case back' }).first().click();
      await page.getByLabel('Its password').fill(PASSWORD);
      await page.keyboard.press('Enter');
      await seen(page, '[data-guide="bring.saves"]').waitFor();
    },
  },
  {
    shot: 'saves-two',
    from: 'saves-back',
    clip: '.shell',
    window: { width: 1366, height: 768 },
    crop: 'full',
    map: true,
    async run({ page, demo, go }) {
      await seen(page, '[data-guide="bring.go"]').click();
      await seen(page, '[data-guide="saves.button"]').waitFor({ timeout: 60_000 });
      const [{ id }] = await heron.ask('GET', '/api/cases');
      await work(heron.page, id, {
        at: { lat: 33.74426, lon: -118.27727 }, // the long white roof by the water
        says: 'A cruise gangway stands on the near bank, so the camera was on the terminal’s roof.',
        place: { label: 'Cruise terminal', lat: 33.7443, lon: -118.2773 },
      });
      await file(heron.page, id, [
        ['east_tower.jpg', 'bridge_channel.jpg', 'iw*0.5:ih*0.5:iw*0.45:ih*0.05'],
        ['stern.jpg', 'channel_departure.jpg', 'iw*0.5:ih*0.5:iw*0.1:ih*0.4'],
        ['cranes.jpg', 'container_yard.jpg', 'iw*0.5:ih*0.5:iw*0.05:ih*0.05'],
      ]);
      await page.reload();
      await save(page);
      // and the first person, who had not seen it, on the same two things
      await go('overview');
      await work(new URL(page.url()).origin, demo.caseId, {
        at: { lat: CAMERA.lat - 0.00012, lon: CAMERA.lon - 0.0002 },
        says: 'A cruise gangway stands on the near bank, so the camera was on the bluff behind it.',
        place: { label: 'Bluff over the terminal', lat: 33.7414, lon: -118.2799 },
      });
      // the map is drawn from the public domain imagery, as every other one of the guide
      await page.route('**/api/satellite/providers', async (route) => {
        const listed = await (await route.fetch()).json();
        await route.fulfill({ json: listed.map((one) => (one.id === 'esri-world-imagery' ? { ...one, ...IMAGERY, id: one.id } : one)) });
      });
      await page.reload();
      await save(page);
      await page.keyboard.press('Escape');
      await seen(page, '[data-guide="saves.button"]').click();
      await panel(page).getByRole('button', { name: 'Put together' }).click();
      await seen(page, '[data-guide="join.question"]').waitFor({ timeout: 60_000 });
    },
    async after({ page }) {
      await page.unrouteAll({ behavior: 'ignoreErrors' });
      await heron?.stop();
      drive?.clear();
      [heron, drive] = [null, null];
    },
  },
];
