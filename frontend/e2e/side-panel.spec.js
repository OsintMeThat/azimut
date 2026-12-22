import { test, expect } from '@playwright/test';
import { CASE_ID, installAppFixture, needsWebGL } from './app.fixture.js';

/**
 * A plugin beside a web page, in the extension's side panel: its tab next to the note's,
 * what it is told of the page in front, a map captured for it, and Azimut opened in a tab
 * on a place. The extension's page is a stand-in, as in `note-panel.spec.js`.
 */

const POST = { access: 'open', url: 'https://x.com/someone/status/844', title: 'Over the desert', selection: 'at noon', post: true, map: false };
const CAPTURE = { id: 'e_cap', type: 'capture', label: 'The dry lake', attrs: { path: 'captures/lake.png', kind: 'image' } };

const MODULE = `
  export const panelIcon = '<svg viewBox="0 0 24 24"><circle cx="12" cy="12" r="9" fill="currentColor"/></svg>';
  export function mount() {}
  export function mountPanel(host) {
    window.beside = host;
    const box = document.createElement('div');
    box.className = 'chat';
    box.innerHTML = '<input aria-label="Ask"><button data-act="read">Read the page</button><button data-act="capture">Capture</button>'
      + '<button data-act="open">See it in Azimut</button><p></p>';
    const say = (what) => { box.querySelector('p').textContent = JSON.stringify(what); };
    box.addEventListener('click', async (event) => {
      const { act } = event.target.dataset;
      if (act === 'read') say(await host.page.read());
      if (act === 'capture') say(await host.page.capture());
      if (act === 'open') say(host.open({ view: 'media', path: 'media/quai.svg' }));
    });
    host.root.append(box);
    say(host.context());
  }
  export function unmountPanel() { window.left = true; }
`;

const host = `<!doctype html><meta charset="utf-8"><body style="margin:0;background:#888">
<iframe src="/#notebook?case=${CASE_ID}&note=case&solo=1&panel=1&testParent=1" title="Notes" style="display:block;width:360px;height:640px;border:0"></iframe>
<script>
  window.told = [];
  window.tab = null;
  addEventListener('message', (event) => {
    if (event.source !== frames[0]) return;
    window.told.push(event.data);
    if (event.data && event.data.azimut === 'note-tab-ask' && window.tab) frames[0].postMessage({ azimut: 'note-tab', v: 1, ...window.tab }, location.origin);
  });
</script>`;

async function framed(page, { module = MODULE } = {}) {
  await installAppFixture(page, {
    catalog: [CAPTURE],
    chains: { e_cap: { entity: CAPTURE, sources: [], lost: [], dependents: [], relations: [] } },
  });
  await page.route('**/api/plugins', (route) => route.fulfill({ json: { api_versions: [1], plugins: [{
    id: 'chat', name: 'Chat', version: '0.1.0', api: 1, description: '', source: 'folder',
    enabled: true, loaded: true, error: null, restart: false, ui: '/plugins/chat/0.1.0/ui/chat.js',
  }] } }));
  await page.route('**/plugins/chat/0.1.0/ui/chat.js*', (route) => route.fulfill({ contentType: 'text/javascript', body: module }));
  await page.route('**/api/satellite/link?*', (route) => route.fulfill({ json: { site: null } }));
  await page.route('**/panel-host.html', (route) => route.fulfill({ contentType: 'text/html', body: host }));
  await page.goto('/panel-host.html');
  return page.frameLocator('iframe');
}
const told = (page) => page.evaluate(() => window.told.map(({ azimut, action }) => action ?? azimut));

test('a plugin has its tab beside the note, and reads the page only from there', async ({ page }) => {
  const frame = await framed(page);
  const tab = (name) => frame.getByRole('tab', { name });
  await expect(tab('Note')).toHaveAttribute('aria-selected', 'true');
  await page.evaluate((post) => { window.tab = post; }, POST);
  // its tab is there, and nothing of it has started
  await expect(tab('Chat')).toBeVisible();
  expect(await told(page)).not.toContain('note-tab-ask');

  await tab('Chat').click();
  const chat = frame.locator('.chat');
  await expect(chat.locator('p')).toContainText(`"caseId":"${CASE_ID}"`);
  await expect(frame.locator('.panel-bar')).toBeHidden();
  await chat.getByRole('button', { name: 'Read the page' }).click();
  await expect(chat.locator('p')).toHaveText(JSON.stringify({ ...POST, place: null }));

  // what was typed stays while the note is shown, and the tab opens again next time
  await chat.getByLabel('Ask').fill('Where is it?');
  await tab('Note').click();
  await expect(chat).toBeHidden();
  await expect(frame.locator('.panel-bar')).toBeVisible();
  await tab('Chat').click();
  await expect(chat.getByLabel('Ask')).toHaveValue('Where is it?');
  await page.reload();
  await expect(tab('Chat')).toHaveAttribute('aria-selected', 'true');
  await expect(chat).toBeVisible();
});

test('a map captured for the plugin goes to it, not into the note', async ({ page }) => {
  const frame = await framed(page);
  await frame.getByRole('tab', { name: 'Chat' }).click();
  await frame.getByRole('button', { name: 'Capture' }).click();
  await expect.poll(() => told(page)).toContain('capture');
  await page.evaluate(() => frames[0].postMessage({ azimut: 'note-put', v: 1, id: 'p1', action: 'picture', url: 'https://maps.example/', title: 'The dry lake', entityId: 'e_cap' }, location.origin));
  await expect(frame.locator('.chat p')).toContainText('"filed":true');
  await expect(frame.locator('.chat p')).toContainText('"path":"captures/lake.png"');
  await frame.getByRole('tab', { name: 'Note' }).click();
  await expect(frame.locator('.panel-bar')).toBeVisible();
  await expect(frame.locator('.side-body').first().getByText('The dry lake')).toHaveCount(0);
});

test('a place opens in Azimut, in a tab of its own', async ({ page, context }) => {
  const frame = await framed(page);
  await frame.getByRole('tab', { name: 'Chat' }).click();
  const [opened] = await Promise.all([context.waitForEvent('page'), frame.getByRole('button', { name: 'See it in Azimut' }).click()]);
  const asked = new URLSearchParams(new URL(opened.url()).hash.split('?')[1]);
  expect(asked.get('case')).toBe(CASE_ID);
  expect(JSON.parse(asked.get('show'))).toEqual({ view: 'media', path: 'media/quai.svg' });
});

test('a second place opens in the same tab, and Back walks the places without the asking', async ({ page, context }) => {
  needsWebGL();
  const module = `let n = 0; export function mount() {} export function mountPanel(host) {
    const button = Object.assign(document.createElement('button'), { textContent: 'Next place' });
    button.onclick = () => { n += 1; host.open({ view: 'satellite', lat: 10 * n, lon: 20, zoom: 12 }); };
    host.root.append(button);
  }`;
  const frame = await framed(page, { module });
  await frame.getByRole('tab', { name: 'Chat' }).click();
  // the shared tab, opened here so that it has the stand-in server before it loads
  const [app] = await Promise.all([context.waitForEvent('page'), page.evaluate(() => { window.open('about:blank', 'azimut-shown'); })]);
  await installAppFixture(app);
  await app.goto('/#files');
  await expect(app.getByRole('button', { name: 'Files', exact: true }).first()).toBeVisible();
  const at = () => app.evaluate(() => location.hash);
  for (const lat of ['10', '20', '30']) {
    await frame.getByRole('button', { name: 'Next place' }).click();
    await expect.poll(at).toMatch(new RegExp(`^#satellite\\?.*ll=${lat}(\\.0+)?(,|%2C)20`));
    expect(context.pages()).toHaveLength(2);
  }
  // never the link that asked, and out of the map in a few presses
  for (let left = 6; left && !(await at()).startsWith('#files'); left -= 1) {
    await app.goBack();
    expect(await at()).not.toContain('show=');
  }
  expect(await at()).toMatch(/^#files/);
});

test('a plugin that does not start says so, and tries again', async ({ page }) => {
  const frame = await framed(page, { module: "export function mount() {} let n = 0; export function mountPanel(host) { n += 1; if (n === 1) throw new Error('no engine'); host.root.textContent = 'Started'; }" });
  await frame.getByRole('tab', { name: 'Chat' }).click();
  await expect(frame.getByRole('alert')).toContainText('Chat did not start: no engine');
  await frame.getByRole('button', { name: 'Try again' }).click();
  await expect(frame.getByText('Started')).toBeVisible();
});
