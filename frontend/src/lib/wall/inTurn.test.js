import { expect, it, vi } from 'vitest';
import { afterLast, allSaved, inTurn, isSaving } from './inTurn.js';

const gated = () => {
  const open = [];
  return { open, save: vi.fn(() => new Promise((done, fail) => { open.push({ done, fail }); })) };
};
const settled = () => new Promise((done) => setTimeout(done));

it('saves once more after the one on its way, however many times the field was left', async () => {
  const { open, save } = gated();
  const run = inTurn(save);
  const first = run('one');
  void run('two');
  void run('three');
  expect(save).toHaveBeenCalledTimes(1);
  open[0].done();
  await settled();
  expect(save).toHaveBeenCalledTimes(2);
  open[1].done();
  await first;
  // each with what the field held as it was left, the last of what waited
  expect(save.mock.calls).toEqual([['one', true], ['three', false]]);
  // the next one goes by itself
  void run();
  expect(save).toHaveBeenCalledTimes(3);
  open[2].done();
});

it('goes on after a save that failed', async () => {
  const { open, save } = gated();
  const run = inTurn(save);
  const first = run();
  open[0].fail(new Error('refused'));
  await expect(first).rejects.toThrow('refused');
  void run();
  expect(save).toHaveBeenCalledTimes(2);
  open[1].done();
});

it('does what is asked of one thing one act after the other, refused or not, and of another at once', async () => {
  const { open, save } = gated();
  const [first, second] = [afterLast('a', save), afterLast('a', save)];
  void afterLast('b', save);
  expect(save).toHaveBeenCalledTimes(2);
  open[0].fail(new Error('refused'));
  await expect(first).rejects.toThrow('refused');
  await settled();
  expect(save).toHaveBeenCalledTimes(3);
  open[2].done('kept');
  await expect(second).resolves.toBe('kept');
  open[1].done();
});

it('says whether anything is on its way, until the last of it', async () => {
  const { open, save } = gated();
  const run = inTurn(save);
  void run();
  void run();
  const waited = allSaved();
  open[0].done();
  await settled();
  expect(isSaving()).toBe(true);
  open[1].done();
  await waited;
  expect(isSaving()).toBe(false);
});
