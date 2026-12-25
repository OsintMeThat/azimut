import { expect, it } from 'vitest';
import { alike, steady } from './steady.js';

it('keeps a value the same object while it says the same', () => {
  const keep = steady();
  const radko = { id: 'radko' };
  const first = keep([['n1', { lost: 2, points: [[0, 1]], leader: radko }], ['n2', { lost: 0 }]]);
  const next = keep([['n1', { lost: 2, points: [[0, 1]], leader: radko }], ['n2', { lost: 1 }]]);
  expect(next.get('n1')).toBe(first.get('n1'));
  expect(next.get('n2')).toEqual({ lost: 1 });
  expect(next.get('n2')).not.toBe(first.get('n2'));
  // one that goes and comes back is a new one
  keep([]);
  expect(keep([['n1', { lost: 2, points: [[0, 1]], leader: radko }]]).get('n1')).not.toBe(first.get('n1'));
});

it('answers the very same map while nothing in it changed, and another once an order did', () => {
  const keep = steady();
  const first = keep([['a', [1]], ['b', [2]]]);
  expect(keep([['a', [1]], ['b', [2]]])).toBe(first);
  const turned = keep([['b', [2]], ['a', [1]]]);
  expect([...turned.keys()]).toEqual(['b', 'a']);
  expect(keep([['b', [2]]]).size).toBe(1);
});

it('tells apart what is not the same shape', () => {
  expect([alike([1], { 0: 1 }), alike({ a: 1 }, { a: 1, b: undefined }), alike(null, {}), alike({ a: { b: 1 } }, { a: { b: 2 } }), alike(NaN, NaN)]).toEqual([false, false, false, false, true]);
});
