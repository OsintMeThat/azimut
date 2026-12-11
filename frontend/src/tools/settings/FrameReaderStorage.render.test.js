// @vitest-environment happy-dom
/** Settings › Storage: the frame reader, its size on the disk and its removal. */
import { afterEach, describe, expect, it, vi } from 'vitest';
import { flushSync, mount, unmount } from 'svelte';

const { api } = vi.hoisted(() => ({ api: { get: vi.fn(), del: vi.fn() } }));
vi.mock('../../lib/api.js', () => ({ api }));

import FrameReaderStorage from './FrameReaderStorage.svelte';

let live = null;
const landed = async () => {
  await new Promise((resolve) => setTimeout(resolve, 0));
  flushSync();
};

async function show() {
  const target = document.createElement('div');
  document.body.append(target);
  live = { component: mount(FrameReaderStorage, { target }), target };
  await landed();
  return target;
}

afterEach(() => {
  if (live) {
    unmount(live.component);
    live.target.remove();
    live = null;
  }
  vi.clearAllMocks();
});

describe('the frame reader in Storage', () => {
  it('says its size on the disk and deletes it on a press', async () => {
    api.get.mockResolvedValue({ state: 'kept', bytes: 97730328, megabytes: 98 });
    api.del.mockResolvedValue({ state: 'none', bytes: null, megabytes: 98 });
    const root = await show();
    expect(api.get).toHaveBeenCalledWith('/api/landmarks/reader');
    expect(root.textContent).toContain('93.2 MB on this machine, used by Landmarks › Find everything.');
    root.querySelector('button').click();
    await landed();
    expect(api.del).toHaveBeenCalledWith('/api/landmarks/reader');
    expect(root.textContent).toContain('Not on this machine: Landmarks › Find everything offers it.');
    expect(root.querySelector('button')).toBeNull();
  });

  it('offers nothing to remove while it is not here, and says a failure', async () => {
    api.get.mockResolvedValue({ state: 'downloading', bytes: null });
    let root = await show();
    expect(root.querySelector('button')).toBeNull();
    unmount(live.component);
    live.target.remove();
    api.get.mockRejectedValue(new Error('Azimut is not running.'));
    root = await show();
    expect(root.textContent).toContain('Azimut is not running.');
  });
});
