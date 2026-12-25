import { describe, expect, it, vi } from 'vitest';
import { dayOf } from './day.js';
import { fileWall, wallFigure } from './figure.js';

const wall = () => {
  const one = { day: dayOf('2016-09-03'), state: { caseId: 'c1', name: 'ring', spec: { view: 'people' } }, retrySave: vi.fn(async () => {}) };
  one.mark = () => { const { name } = one.state; return () => one.state.name === name; };
  return one;
};
const PAGE = { svg: '<svg/>', width: 900, height: 600, title: 'Harbour ring', filename: 'Harbour-ring' };
const toPng = vi.fn(async () => 'AAAA');
const reload = vi.fn(async () => {});

describe('a wall put in a note', () => {
  it('files its picture with the wall, the day and the reading, saved first', async () => {
    const held = wall();
    const post = vi.fn(async () => { expect(held.retrySave).toHaveBeenCalled(); return { path: 'media/x.png', entity: 'e1', reused: false }; });
    const filed = await fileWall({ wall: held, page: PAGE, post, toPng, reload });
    expect(reload).toHaveBeenCalledOnce(); // or the note shows an address nothing answers to
    const [url, form] = post.mock.calls[0];
    expect(url).toBe('/api/cases/c1/walls/ring/figure');
    expect(['filename', 'day', 'view', 'reuse'].map((field) => form.get(field))).toEqual(['Harbour-ring', '2016-09-03', 'people', 'true']);
    expect(form.get('key')).toMatch(/^[0-9a-f]{64}$/);
    expect(filed).toEqual({ entity: { id: 'e1' }, label: 'Harbour ring', fresh: true, width: 900, height: 600 });
  });

  it('gives one drawing one key, so that a second press cites the first', async () => {
    const post = vi.fn(async () => ({ entity: 'e1', reused: true }));
    for (const svg of ['<svg/>', '<svg/>', '<svg id="b"/>']) await fileWall({ wall: wall(), page: { ...PAGE, svg }, post, toPng, reload });
    const [a, b, c] = post.mock.calls.map(([, form]) => form.get('key'));
    expect([a === b, a === c]).toEqual([true, false]);
  });

  it('is drawn when it is put, not when it is offered', async () => {
    const draw = vi.fn(async () => PAGE);
    const offer = wallFigure({ wall: wall(), draw, post: async () => ({ entity: 'e1' }), toPng, reload });
    expect(offer.label).toBe('This wall as a picture');
    expect(draw).not.toHaveBeenCalled();
  });

  it('is filed under the wall it was drawn from, whichever is open by then', async () => {
    const held = wall();
    const post = vi.fn(async () => ({ entity: 'e1' }));
    const draw = async () => { held.state = { caseId: 'c2', name: 'other', spec: { view: 'orbat' } }; return PAGE; };
    await wallFigure({ wall: held, draw, post, toPng, reload }).put();
    const [url, form] = post.mock.calls[0];
    expect([url, form.get('view')]).toEqual(['/api/cases/c1/walls/ring/figure', 'people']);
    expect(held.retrySave).not.toHaveBeenCalled(); // the other one has its own save
  });
});
