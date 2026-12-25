// @vitest-environment happy-dom
/** The folder picker answering a folder rather than saving an export destination. */
import { afterEach, describe, expect, it, vi } from 'vitest';
import { flushSync, mount, unmount } from 'svelte';

const get = vi.fn();
const put = vi.fn();
vi.mock('../lib/api.js', () => ({ api: { get: (...args) => get(...args), put: (...args) => put(...args), post: vi.fn() } }));
const { default: ExportFolderPicker } = await import('./ExportFolderPicker.svelte');

let app;
async function open(props) {
  get.mockImplementation(async (path) => (path === '/api/folders/roots'
    ? { roots: [{ path: '/disk', label: 'Disk' }] }
    : { path: '/disk', crumbs: [], folders: [], writable: false, truncated: false }));
  app = mount(ExportFolderPicker, { target: document.body, props });
  await vi.waitFor(() => {
    flushSync();
    expect(document.querySelector('.folders')).toBeTruthy();
  });
}
const button = (label) => [...document.querySelectorAll('button')].find((one) => one.textContent.trim() === label);

afterEach(() => {
  unmount(app);
  document.body.innerHTML = '';
  vi.clearAllMocks();
});

describe('a folder only picked', () => {
  it('is answered, with nothing saved, even where nothing can be written', async () => {
    const onpick = vi.fn();
    await open({ title: 'Look in a folder', confirmLabel: 'Look here', reading: true, onpick });
    expect(document.querySelector('[role="dialog"]').getAttribute('aria-label')).toBe('Look in a folder');
    expect(button('New folder')).toBeUndefined();
    expect(document.body.textContent).not.toContain("can't write");
    button('Look here').click();
    expect(onpick).toHaveBeenCalledWith('/disk');
    expect(put).not.toHaveBeenCalled();
  });

  it('still has to be written in when it will be', async () => {
    await open({ onpick: vi.fn() });
    expect(button('Use this folder').disabled).toBe(true);
    expect(button('New folder')).toBeTruthy();
  });
});
