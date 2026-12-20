import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

/**
 * How the Notebook saves a library (`libraries.svelte.js`): a run of changes is one save of the
 * last state, and what is on screen is kept until a save of it is answered, through a failed
 * save, a save still running, a case switched and a read answered late.
 */

vi.mock('../api.js', () => ({ api: { get: vi.fn(), put: vi.fn(), post: vi.fn(), del: vi.fn() } }));

let api;
let store;

/** A promise the test settles itself. */
function later() {
  let settle;
  let fail;
  const promise = new Promise((resolve, reject) => { settle = resolve; fail = reject; });
  return { promise, settle, fail };
}

const library = (over = {}) => ({ id: 'lib-1', title: 'Reading', revision: 1, left_out: [], shelves: [], ...over });
const shelf = (name) => ({ id: `s-${name}`, name, notes: [], hidden: [], shelves: [] });

beforeEach(async () => {
  vi.useFakeTimers();
  vi.resetModules();
  ({ api } = await import('../api.js'));
  for (const call of Object.values(api)) call.mockReset();
  store = await import('./libraries.svelte.js');
  api.get.mockResolvedValue({ items: [library()] });
  await store.loadLibraries('case-a');
});

afterEach(() => {
  vi.useRealTimers();
});

describe('saving a library', () => {
  it('saves a run of changes once, as the last change left it', async () => {
    api.put.mockImplementation(async (_url, sent) => ({ ...library(), ...sent, revision: 2 }));
    store.changeLibrary('case-a', library({ shelves: [shelf('One')] }));
    store.changeLibrary('case-a', library({ shelves: [shelf('One'), shelf('Two')] }));
    expect(store.libraryState.saving).toEqual(['lib-1']);
    await vi.advanceTimersByTimeAsync(store.SAVE_DELAY);
    expect(api.put).toHaveBeenCalledTimes(1);
    expect(api.put.mock.calls[0][0]).toBe('/api/cases/case-a/libraries/lib-1');
    expect(api.put.mock.calls[0][1].shelves.map((one) => one.name)).toEqual(['One', 'Two']);
    expect(store.libraryState.saving).toEqual([]);
    expect(store.libraryById('lib-1').revision).toBe(2);
  });

  it('saves a change made while a save runs after it, and keeps it on screen meanwhile', async () => {
    const first = later();
    api.put.mockReturnValueOnce(first.promise);
    store.changeLibrary('case-a', library({ shelves: [shelf('One')] }));
    await vi.advanceTimersByTimeAsync(store.SAVE_DELAY);
    store.changeLibrary('case-a', library({ shelves: [shelf('One'), shelf('Two')] }));
    first.settle({ ...library({ shelves: [shelf('One')] }), revision: 2 });
    await vi.advanceTimersByTimeAsync(0);
    // the first answer does not take back the second change
    expect(store.libraryById('lib-1').shelves.map((one) => one.name)).toEqual(['One', 'Two']);
    api.put.mockImplementation(async (_url, sent) => ({ ...library(), ...sent, revision: 3 }));
    await vi.advanceTimersByTimeAsync(store.SAVE_DELAY);
    expect(api.put).toHaveBeenCalledTimes(2);
    expect(api.put.mock.calls[1][1].shelves.map((one) => one.name)).toEqual(['One', 'Two']);
    expect(store.libraryState.saving).toEqual([]);
  });

  it('keeps a change whose save failed, says so, and saves it again with the next read', async () => {
    api.put.mockRejectedValueOnce(new Error('disk full'));
    store.changeLibrary('case-a', library({ shelves: [shelf('Kept')] }));
    await vi.advanceTimersByTimeAsync(store.SAVE_DELAY);
    expect(store.libraryState.saveError).toBe('Reading: disk full');
    expect(store.libraryState.saving).toEqual(['lib-1']);
    // a read of the case still shows the change, and saves it
    api.get.mockResolvedValue({ items: [library()] });
    api.put.mockImplementation(async (_url, sent) => ({ ...library(), ...sent, revision: 2 }));
    await store.loadLibraries('case-a');
    expect(store.libraryById('lib-1').shelves.map((one) => one.name)).toEqual(['Kept']);
    await vi.advanceTimersByTimeAsync(0);
    expect(api.put).toHaveBeenCalledTimes(2);
    expect(store.libraryState.saveError).toBe('');
    expect(store.libraryState.saving).toEqual([]);
  });

  it('saves to its own case a change left waiting when the case is switched', async () => {
    api.put.mockImplementation(async (_url, sent) => ({ ...library(), ...sent, revision: 2 }));
    store.changeLibrary('case-a', library({ shelves: [shelf('One')] }));
    store.flushLibraries();
    api.get.mockResolvedValue({ items: [] });
    await store.loadLibraries('case-b');
    await vi.advanceTimersByTimeAsync(0);
    expect(api.put).toHaveBeenCalledTimes(1);
    expect(api.put.mock.calls[0][0]).toBe('/api/cases/case-a/libraries/lib-1');
    expect(store.libraryState.caseId).toBe('case-b');
    expect(store.libraryState.items).toEqual([]);
  });

  it('keeps what a save answered over a read answered with an older revision', async () => {
    api.put.mockImplementation(async (_url, sent) => ({ ...library(), ...sent, revision: 2 }));
    store.changeLibrary('case-a', library({ shelves: [shelf('Saved')] }));
    await vi.advanceTimersByTimeAsync(store.SAVE_DELAY);
    api.get.mockResolvedValue({ items: [library({ revision: 1 })] });
    await store.loadLibraries('case-a');
    expect(store.libraryById('lib-1').shelves.map((one) => one.name)).toEqual(['Saved']);
    // a newer revision from the server, written by a program, is shown
    api.get.mockResolvedValue({ items: [library({ revision: 3, title: 'Renamed' })] });
    await store.loadLibraries('case-a');
    expect(store.libraryById('lib-1').title).toBe('Renamed');
  });

  it('drops the waiting save of a library deleted', async () => {
    api.del.mockResolvedValue({ moved: 1 });
    store.changeLibrary('case-a', library({ shelves: [shelf('Gone')] }));
    await store.deleteLibrary('case-a', 'lib-1');
    await vi.advanceTimersByTimeAsync(store.SAVE_DELAY);
    expect(api.put).not.toHaveBeenCalled();
    expect(store.libraryState.saving).toEqual([]);
    expect(store.libraryState.items).toEqual([]);
  });
});
