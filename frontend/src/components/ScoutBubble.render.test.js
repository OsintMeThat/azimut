// @vitest-environment happy-dom
/**
 * Scout's bubble before Scout is on: shown once the plugins are read, silent on the network
 * until its press, and gone when Scout runs or the analyst hides it.
 */
import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import { flushSync, mount, tick, unmount } from 'svelte';

const mocks = vi.hoisted(() => ({ api: { get: vi.fn(), post: vi.fn(), put: vi.fn(), del: vi.fn(), patch: vi.fn() } }));
vi.mock('../lib/api.js', () => ({ api: mocks.api }));

const { default: ScoutBubble } = await import('./ScoutBubble.svelte');
const { pluginsState } = await import('../lib/plugins/host.svelte.js');
const { prefs, uiState } = await import('../lib/state.svelte.js');

const plugin = (extra = {}) => ({ id: 'scout', name: 'Scout', version: '0.16.0+public', enabled: true, loaded: true, error: null, restart: false, ui: null, ...extra });
const listing = (...plugins) => ({ api_versions: [1], plugins, installed: 'scout' });

let held;
beforeEach(() => {
  pluginsState.list = [];
  pluginsState.failed = {};
  pluginsState.read = true;
  prefs.scoutBubble = true;
  uiState.focusMode = false;
  localStorage.clear();
});
afterEach(() => {
  if (held) unmount(held);
  held = null;
  document.body.innerHTML = '';
  uiState.toasts.splice(0);
  vi.resetAllMocks();
});

async function settle() {
  for (let round = 0; round < 8; round++) { await tick(); await Promise.resolve(); }
  flushSync();
}
const bubble = () => document.querySelector('.scout-bubble');
const card = () => document.querySelector('.scout-card');
const control = (label) => [...card().querySelectorAll('button, a')].find((one) => one.textContent.trim().startsWith(label));
async function show() {
  held = mount(ScoutBubble, { target: document.body });
  await settle();
}
async function open() {
  await show();
  bubble().click();
  await settle();
}

it('waits for the plugins to be read, then shows with nothing asked of the server', async () => {
  pluginsState.read = false;
  await show();
  expect(bubble()).toBeNull();
  pluginsState.read = true;
  await settle();
  expect(bubble()).not.toBeNull();
  expect(card()).toBeNull();
  for (const call of Object.values(mocks.api)) expect(call).not.toHaveBeenCalled();
});

it('says what Scout does and runs on before a press installs it', async () => {
  await open();
  expect(card().textContent).toContain('Answers from the case you have open');
  expect(card().textContent).toMatch(/Claude plan \(Pro or higher\) or ChatGPT plan/);
  expect(card().textContent).toMatch(/goes\s+to that provider/);
  expect(card().textContent).toMatch(/osintmethat\.com/);
  expect(card().textContent).toMatch(/runs code on this\s+computer/);
  expect(control('Its page').href).toBe('https://osintmethat.com/azimut/#scout');
  expect(mocks.api.post).not.toHaveBeenCalled();
});

it('installs Scout on the press and leaves its place to it', async () => {
  mocks.api.post.mockResolvedValue(listing(plugin()));
  await open();
  control('Install Scout').click();
  await settle();
  expect(mocks.api.post).toHaveBeenCalledWith('/api/plugins/scout/download');
  expect(bubble()).toBeNull();
  expect(card()).toBeNull();
  expect(uiState.toasts.map((toast) => toast.message)).toContain('Scout is on: press it to choose Claude or ChatGPT');
});

it('says why an install did not go through, and offers it again', async () => {
  mocks.api.post.mockRejectedValue(new Error('osintmethat.com could not be reached'));
  await open();
  control('Install Scout').click();
  await settle();
  expect(card().querySelector('[role="alert"]').textContent).toContain('That did not work: osintmethat.com could not be reached');
  expect(control('Install Scout').disabled).toBe(false);
});

it('switches on a Scout that is off, and says when one waits for a restart or did not start', async () => {
  pluginsState.list = [plugin({ enabled: false, loaded: false })];
  mocks.api.post.mockResolvedValue(listing(plugin({ loaded: false, restart: true })));
  await open();
  control('Switch it on').click();
  await settle();
  expect(mocks.api.post).toHaveBeenCalledWith('/api/plugins/scout/enable');
  expect(card().textContent).toContain('Restart Azimut to load Scout 0.16.0+public.');
  pluginsState.list = [plugin({ loaded: false, error: 'a file changed since it was signed' })];
  await settle();
  expect(card().textContent).toContain('Scout did not start: a file changed since it was signed');
  control('Open Settings').click();
  await settle();
  expect([uiState.tool, uiState.settingsTab]).toEqual(['settings', 'plugins']);
  expect(card()).toBeNull();
});

it('is gone while Scout runs, and in focus mode', async () => {
  pluginsState.list = [plugin()];
  await show();
  expect(bubble()).toBeNull();
  pluginsState.list = [];
  uiState.focusMode = true;
  await settle();
  expect(bubble()).toBeNull();
  uiState.focusMode = false;
  await settle();
  expect(bubble()).not.toBeNull();
});

it('hides for good on Hide', async () => {
  mocks.api.put.mockResolvedValue({ scout_bubble: false });
  await open();
  control('Hide this bubble').click();
  await settle();
  expect(mocks.api.put).toHaveBeenCalledWith('/api/settings/prefs', { scout_bubble: false });
  expect(bubble()).toBeNull();
  expect(uiState.toasts.at(-1).message).toContain('Settings › Plugins shows it again');
});

it('closes on Escape and on a press elsewhere, before anything under it hears the key', async () => {
  const under = vi.fn();
  document.addEventListener('keydown', under);
  await open();
  window.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true, cancelable: true }));
  await settle();
  expect(card()).toBeNull();
  bubble().click();
  await settle();
  expect(card()).not.toBeNull();
  document.body.dispatchEvent(new PointerEvent('pointerdown', { bubbles: true }));
  await settle();
  expect(card()).toBeNull();
  document.removeEventListener('keydown', under);
  expect(under).not.toHaveBeenCalled();
});

it('is dragged out of the way, keeps its place and opens nothing at the end of the drag', async () => {
  await show();
  const at = (type, x, y, buttons = type === 'pointerup' ? 0 : 1) =>
    bubble().dispatchEvent(new PointerEvent(type, { bubbles: true, button: 0, buttons, clientX: x, clientY: y, pointerId: 1 }));
  at('pointerdown', window.innerWidth - 40, window.innerHeight - 40);
  at('pointermove', 60, 200);
  await settle();
  expect(bubble().classList.contains('dragging')).toBe(true);
  at('pointerup', 60, 200);
  bubble().click();
  await settle();
  expect(card()).toBeNull();
  expect(bubble().style.transform).toMatch(/^translate\(20px, /);
  const kept = JSON.parse(localStorage.getItem('azimut.scout.bubble'));
  expect(kept.right).toBe(window.innerWidth - 20 - 56);
  // the next press is a press
  at('pointerdown', 40, 200);
  at('pointerup', 40, 200);
  bubble().click();
  await settle();
  expect(card()).not.toBeNull();
  // one the browser took over moves it no more, with a button held or not
  const rests = bubble().style.transform;
  at('pointerdown', 40, 200);
  at('pointercancel', 40, 200, 0);
  at('pointermove', 400, 300, 0);
  at('pointermove', 400, 300);
  await settle();
  expect(bubble().style.transform).toBe(rests);
});
