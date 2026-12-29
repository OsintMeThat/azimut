import { readFileSync } from 'node:fs';
import { describe, expect, it, vi } from 'vitest';
import { videoTurn } from './videoTurn.js';

describe('one video at a time', () => {
  it('has the second wait for the first, whichever it is, and says so', async () => {
    const first = await videoTurn();
    const waiting = vi.fn();
    let second = null;
    const asked = videoTurn({ waiting }).then((end) => { second = end; });
    await new Promise((resolve) => setTimeout(resolve, 5));
    expect([second, waiting.mock.calls.length]).toEqual([null, 1]);
    first();
    await asked;
    expect(second).toBeTypeOf('function');
    second();
    // nothing being made: nobody waits, and one ended twice ends no other
    const third = await videoTurn({ waiting });
    first();
    expect(waiting).toHaveBeenCalledTimes(1);
    const fourth = videoTurn({ waiting });
    await Promise.resolve();
    expect(waiting).toHaveBeenCalledTimes(2);
    third();
    (await fourth)();
  });

  it('gives its wait up when stopped, and leaves the turn to the next', async () => {
    const first = await videoTurn();
    const stop = new AbortController();
    const waiting = videoTurn({ signal: stop.signal });
    stop.abort();
    await expect(waiting).rejects.toMatchObject({ name: 'AbortError' });
    await expect(videoTurn({ signal: AbortSignal.abort() })).rejects.toMatchObject({ name: 'AbortError' });
    first();
    (await videoTurn())();
  });

  it('is taken by a plate played out, and given back however its export ends', () => {
    // the whole tool is too much to mount for it (tools/plate/plateNote.test.js reads it so too)
    const source = readFileSync(new URL('../tools/MapPlate.svelte', import.meta.url), 'utf8');
    const run = source.slice(source.indexOf('async function runExport('), source.indexOf('function toPost('));
    expect(run).toMatch(/if \(format === 'gif' \|\| format === 'mp4'\) \{\s*over = await videoTurn\(\{ signal: run\.signal/);
    expect(run.slice(run.indexOf('} finally {'))).toContain('over?.();');
  });
});
