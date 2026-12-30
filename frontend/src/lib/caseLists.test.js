import { beforeEach, expect, it, vi } from 'vitest';

const { api } = vi.hoisted(() => ({ api: { get: vi.fn() } }));
vi.mock('./api.js', () => ({ api }));

const { sharedMedia } = await import('./caseLists.js');

let answers;
beforeEach(() => {
  answers = [];
  api.get.mockReset();
  api.get.mockImplementation(() => new Promise((resolve, reject) => answers.push({ resolve, reject })));
});

it('asks once for everyone reading the same revision', async () => {
  const both = Promise.all([sharedMedia('a', 4), sharedMedia('a', 4)]);
  answers[0].resolve([{ path: 'media/x.png' }]);
  const [one, other] = await both;
  expect(api.get.mock.calls).toEqual([['/api/cases/a/media']]);
  one[0].title = 'Mine';
  expect(other).toEqual([{ path: 'media/x.png' }]);
});

it('asks again for another revision, another case, and once it answered', async () => {
  const first = sharedMedia('a', 4);
  void sharedMedia('a', 5);
  void sharedMedia('b', 4);
  expect(api.get).toHaveBeenCalledTimes(3);
  answers[0].resolve([]);
  await first;
  void sharedMedia('a', 4);
  expect(api.get).toHaveBeenCalledTimes(4);
});

it('keeps no failure', async () => {
  const first = sharedMedia('c', 1);
  answers[0].reject(new Error('no answer'));
  await expect(first).rejects.toThrow('no answer');
  const next = sharedMedia('c', 1);
  answers[1].resolve([]);
  expect(await next).toEqual([]);
});
