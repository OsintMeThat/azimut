// @vitest-environment happy-dom
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { flushSync, mount, unmount } from 'svelte';

/** The side panel: the note alone with no plugin beside it, else a tab for each. */

const { get, post } = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn() }));
vi.mock('../lib/api.js', () => ({ api: { get, post, put: vi.fn(), del: vi.fn(), patch: vi.fn(), postBytes: vi.fn() } }));
const { modules } = vi.hoisted(() => ({ modules: {} }));
vi.mock('../lib/plugins/beside.svelte.js', async (actual) => {
  const real = await actual();
  return { ...real, pluginsBeside: () => real.pluginsBeside({ importModule: async (url) => modules[url]?.() }) };
});
vi.mock('./NotePanel.svelte', async () => ({ default: (await import('./SidePanel.note.fixture.svelte')).default }));

const { caseState } = await import('../lib/state.svelte.js');
const { default: SidePanel } = await import('./SidePanel.svelte');

let target;
let app;
let errors;
const plugin = (id, name, fields = {}) => ({ id, name, loaded: true, ui: `/plugins/${id}/1/ui.js`, ...fields });

async function settle() {
  for (let round = 0; round < 40; round += 1) await Promise.resolve();
  flushSync();
}
async function open(plugins) {
  get.mockImplementation(async (url) => (url === '/api/plugins' ? { plugins } : {}));
  target = document.createElement('div');
  document.body.append(target);
  app = mount(SidePanel, { target });
  await settle();
}
const tabs = () => [...target.querySelectorAll('[role="tab"]')].map((one) => one.textContent.trim());
const press = async (name) => {
  [...target.querySelectorAll('[role="tab"]')].find((one) => one.textContent.trim() === name).click();
  await settle();
};
const note = () => target.querySelector('.stub-note');

beforeEach(() => {
  localStorage.clear();
  errors = vi.spyOn(console, 'error').mockImplementation(() => {});
  for (const key of Object.keys(modules)) delete modules[key];
  caseState.current = { id: 'case-a', name: 'Harbour strike', folders: [] };
});
afterEach(async () => {
  if (app) await unmount(app);
  app = null;
  target.remove();
  errors.mockRestore();
});

describe('the side panel', () => {
  it('is the note alone when no plugin sits beside a page', async () => {
    modules['/plugins/a/1/ui.js'] = async () => ({ mount() {} });
    await open([plugin('a', 'A'), plugin('b', 'B', { loaded: false }), plugin('c', 'C', { ui: null })]);
    expect(tabs()).toEqual([]);
    expect(note().dataset).toMatchObject({ shown: 'true', cased: 'true' });
  });

  it('gives a plugin its tab, mounted at the first press and kept behind the note', async () => {
    let host;
    const mountPanel = vi.fn((given) => {
      host = given;
      given.root.textContent = 'Beside';
    });
    modules['/plugins/scout/1/ui.js'] = async () => ({ mount() {}, mountPanel, panelIcon: '<svg data-mine="1"></svg>' });
    await open([plugin('scout', 'Scout')]);
    expect(tabs()).toEqual(['Note', 'Scout']);
    expect(target.querySelector('.mark svg').dataset.mine).toBe('1');
    expect(note().dataset).toMatchObject({ shown: 'true', cased: 'false' });
    expect(mountPanel).not.toHaveBeenCalled();

    await press('Scout');
    expect(mountPanel).toHaveBeenCalledOnce();
    expect(note().dataset.shown).toBe('false');
    expect(host.place).toBe('panel');
    expect(host.show).toBeUndefined();
    expect(host.map).toBeUndefined();
    expect(host.context()).toEqual({ caseId: 'case-a', caseName: 'Harbour strike', workspace: null, tool: null, mapView: null });
    expect(() => host.on('nope', () => {})).toThrow(/no event/);

    const heard = vi.fn();
    const off = host.on('case', heard);
    caseState.current = { id: 'case-b', name: 'Dock fire', folders: [] };
    await settle();
    expect(heard).toHaveBeenCalledWith(expect.objectContaining({ caseId: 'case-b', caseName: 'Dock fire' }));
    off();

    await press('Note');
    await press('Scout');
    expect(mountPanel).toHaveBeenCalledOnce();
    expect(localStorage.getItem('azimut:sidePanel')).toBe('scout');
  });

  it('opens on the tab last shown, while its plugin is there', async () => {
    const mountPanel = vi.fn();
    modules['/plugins/scout/1/ui.js'] = async () => ({ mountPanel });
    localStorage.setItem('azimut:sidePanel', 'scout');
    await open([plugin('scout', 'Scout')]);
    expect(mountPanel).toHaveBeenCalledOnce();
    await unmount(app);
    target.remove();
    await open([]);
    expect(note().dataset.shown).toBe('true');
  });

  it('says why a plugin did not start, and tries again', async () => {
    let bad = true;
    const unmountPanel = vi.fn();
    modules['/plugins/scout/1/ui.js'] = async () => ({
      mountPanel(host) {
        if (bad) throw new Error('no key');
        host.root.textContent = 'Beside';
      },
      unmountPanel,
    });
    await open([plugin('scout', 'Scout')]);
    await press('Scout');
    expect(target.querySelector('.failed').textContent).toContain('Scout did not start: no key');
    expect(target.querySelectorAll('.azimut-plugin-beside')).toHaveLength(0);
    bad = false;
    target.querySelector('.failed button').click();
    await settle();
    expect(target.querySelector('.failed')).toBeNull();
    expect(target.querySelector('.azimut-plugin-beside').textContent).toBe('Beside');
  });

  it('picks the case from the tabs, through the note', async () => {
    modules['/plugins/scout/1/ui.js'] = async () => ({ mountPanel() {} });
    await open([plugin('scout', 'Scout')]);
    target.querySelector('.in-case').click();
    await settle();
    expect(note().dataset.asked).toBe('1');
  });
});
