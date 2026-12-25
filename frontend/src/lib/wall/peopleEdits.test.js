import { describe, expect, it } from 'vitest';
import { drawLine, frames, groupUp, moveTo, regroup, takeOff } from './peopleEdits.js';
import { emptySpec } from './spec.js';

function wall() {
  const spec = emptySpec();
  spec.people.cards = { a: { x: 0, y: 0, auto: true }, b: { x: 200, y: 0 }, c: { x: 800, y: 600 } };
  spec.people.free = [{ id: 't', kind: 'theory', text: 'He sold them', x: 400, y: 0 }, { id: 'n', kind: 'note', text: 'Ask again', x: 400, y: 300 }];
  return spec;
}
const boxes = (spec) => new Map([...Object.entries(spec.people.cards), ...spec.people.free.map((card) => [card.id, card])].map(([id, at]) => [id, { id, x: at.x, y: at.y, w: 100, h: 60 }]));

describe('the layout of a People wall', () => {
  it('keeps where a hand put a card, and that a hand did', () => {
    const spec = wall();
    moveTo(spec, new Map([['a', { x: 10.4, y: 20.6 }], ['n', { x: 5, y: 6 }]]));
    expect(spec.people.cards.a).toEqual({ x: 10, y: 21 });
    expect(spec.people.free[1]).toMatchObject({ x: 5, y: 6, text: 'Ask again' });
    moveTo(spec, new Map([['b', { x: 1, y: 2 }]]), { auto: true });
    expect(spec.people.cards.b).toEqual({ x: 1, y: 2, auto: true });
  });

  it('takes a card off with its place in a group, and a theory with its lines', () => {
    const spec = wall();
    groupUp(spec, ['a', 'b'], 'The Vescars');
    drawLine(spec, { from: 'c', to: 't', side: 1 });
    takeOff(spec, ['a', 't']);
    expect(Object.keys(spec.people.cards)).toEqual(['b', 'c']);
    expect(spec.people.lines).toEqual([]);
    expect(spec.people.groups[0].of).toEqual(['b']);
    takeOff(spec, ['b']);
    expect(spec.people.groups).toEqual([]);
  });

  it('a card is in one group at a time', () => {
    const spec = wall();
    groupUp(spec, ['a', 'b'], 'One');
    groupUp(spec, ['b', 'c'], 'Two');
    expect(spec.people.groups.map((group) => [group.name, group.of])).toEqual([['One', ['a']], ['Two', ['b', 'c']]]);
  });

  it('a card brought into a frame joins, one drawn out of it leaves', () => {
    const spec = wall();
    groupUp(spec, ['a', 'b']);
    const over = boxes(spec);
    over.set('c', { ...over.get('c'), x: 90, y: 5 });
    const [joined] = frames(spec.people.groups, over, new Set(['c']));
    expect(joined).toMatchObject({ joins: true, ids: ['a', 'b', 'c'] });
    regroup(spec, [joined]);
    expect(spec.people.groups[0].of).toEqual(['a', 'b', 'c']);

    const out = boxes(spec);
    out.set('c', { ...out.get('c'), x: 90, y: 5 });
    out.set('b', { ...out.get('b'), x: 900, y: 0 });
    regroup(spec, frames(spec.people.groups, out, new Set(['b'])));
    expect(spec.people.groups[0].of).toEqual(['a', 'c']);
  });

  it('a whole group moved stays whole', () => {
    const spec = wall();
    groupUp(spec, ['a', 'b']);
    const [frame] = frames(spec.people.groups, boxes(spec), new Set(['a', 'b']));
    expect(frame).toMatchObject({ ids: ['a', 'b'], joins: false });
    expect(frame.x).toBeLessThan(0);
    expect(frame.w).toBeGreaterThan(300);
  });

  it('draws a line toward the theory it weighs', () => {
    const spec = wall();
    drawLine(spec, { from: 't', to: 'c', side: -1 });
    expect(spec.people.lines[0]).toMatchObject({ from: 'c', to: 't', side: -1 });
    drawLine(spec, { from: 'n', to: 'c', text: 'see' });
    expect(spec.people.lines[1]).toMatchObject({ from: 'n', to: 'c', side: 0, text: 'see' });
  });
});
