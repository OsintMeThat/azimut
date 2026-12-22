import { afterEach, describe, expect, it, vi } from 'vitest';

const mocks = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn() }));
vi.mock('../api.js', () => ({ api: { get: mocks.get, post: mocks.post } }));
vi.mock('../notesExport.js', () => ({ asSvg: (svg) => svg, drawDiagrams: vi.fn(async (fences) => Object.fromEntries(fences.map((one) => [one.key, `<svg>${one.source}</svg>`]))) }));

const { checkLibrary, exportLibrary, follow, settleJob, stopJob, weight } = await import('./libraryExport.js');

afterEach(() => vi.clearAllMocks());
const now = () => Promise.resolve();

describe('a library exported', () => {
  it('follows a job to its end, saying its id and how far it got', async () => {
    mocks.get.mockResolvedValueOnce({ id: 'j1', status: 'running', progress: { done: 3, total: 9, stage: 'Writing the pages' } })
      .mockResolvedValueOnce({ id: 'j1', status: 'done', progress: { done: 9, total: 9 }, file: 'x.zip' });
    const onjob = vi.fn();
    const onprogress = vi.fn();
    const end = await follow('c 1', 'e_lib', { id: 'j1', status: 'running' }, { onjob, onprogress, wait: now });
    expect(end.file).toBe('x.zip');
    expect(onjob).toHaveBeenCalledWith('j1');
    expect(onprogress.mock.calls.map(([one]) => one.done)).toEqual([3, 9]);
    expect(mocks.get).toHaveBeenCalledWith('/api/cases/c%201/libraries/e_lib/export/j1');
  });

  it('stops following when asked', async () => {
    const end = await follow('c1', 'e_lib', { id: 'j1', status: 'running' }, { stopped: () => true, wait: now });
    expect(end.status).toBe('running');
    expect(mocks.get).not.toHaveBeenCalled();
  });

  it('checks with the choices made, and exports with the diagrams the check listed drawn', async () => {
    mocks.post.mockResolvedValue({ id: 'j2', status: 'done' });
    await checkLibrary('c1', 'e_lib', { edition: 'public', outside: 'text', pictures: 'screen' });
    expect(mocks.post).toHaveBeenCalledWith('/api/cases/c1/libraries/e_lib/export/check', { edition: 'public', outside: 'text', pictures: 'screen' });
    await exportLibrary('c1', 'e_lib', { edition: 'internal', outside: 'annex', pictures: 'full' }, [{ key: 'k1', source: 'graph TB' }]);
    expect(mocks.post).toHaveBeenLastCalledWith('/api/cases/c1/libraries/e_lib/export',
      { edition: 'internal', outside: 'annex', pictures: 'full', diagrams: { k1: '<svg>graph TB</svg>' } });
  });

  it('stops a job, and nothing at all without one', async () => {
    mocks.post.mockResolvedValue({ status: 'cancelled' });
    await stopJob('c1', 'e_lib', 'j3');
    expect(mocks.post).toHaveBeenCalledWith('/api/cases/c1/libraries/e_lib/export/j3/cancel');
    expect(await stopJob('c1', 'e_lib', '')).toBe(null);
  });

  it('says a weight as a person would', () => {
    expect([weight(828_000), weight(48_300_000), weight(1_240_000_000), weight(0)]).toEqual(['828 KB', '48 MB', '1.2 GB', '1 KB']);
  });
});

describe('a job let go', () => {
  it('is stopped, then waited for until the server no longer holds it', async () => {
    mocks.post.mockResolvedValue({ status: 'running' });
    mocks.get.mockResolvedValueOnce({ status: 'running' }).mockResolvedValueOnce({ status: 'cancelled' });
    await settleJob('c1', 'e_lib', 'j4', { wait: now });
    expect(mocks.post).toHaveBeenCalledWith('/api/cases/c1/libraries/e_lib/export/j4/cancel');
    expect(mocks.get).toHaveBeenCalledTimes(2);
    await settleJob('c1', 'e_lib', '', { wait: now });
    expect(mocks.post).toHaveBeenCalledTimes(1);
  });
});
