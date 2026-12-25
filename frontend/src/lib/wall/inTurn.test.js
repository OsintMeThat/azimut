import { expect, it, vi } from 'vitest';
import { inTurn } from './inTurn.js';

const gated = () => {
  const open = [];
  return { open, save: vi.fn(() => new Promise((done, fail) => { open.push({ done, fail }); })) };
};
const settled = () => new Promise((done) => setTimeout(done));

it('saves once more after the one on its way, however many times the field was left', async () => {
  const { open, save } = gated();
  const run = inTurn(save);
  const first = run();
  void run();
  void run();
  expect(save).toHaveBeenCalledTimes(1);
  open[0].done();
  await settled();
  expect(save).toHaveBeenCalledTimes(2);
  open[1].done();
  await first;
  expect(save).toHaveBeenCalledTimes(2);
  // the next one goes by itself
  void run();
  expect(save).toHaveBeenCalledTimes(3);
});

it('goes on after a save that failed', async () => {
  const { open, save } = gated();
  const run = inTurn(save);
  const first = run();
  open[0].fail(new Error('refused'));
  await expect(first).rejects.toThrow('refused');
  void run();
  expect(save).toHaveBeenCalledTimes(2);
});
