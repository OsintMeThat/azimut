import { beforeEach, describe, expect, it, vi } from 'vitest';

let closing = [];
vi.mock('svelte', async (original) => ({ ...(await original()), onDestroy: (go) => closing.push(go) }));
const { leavesDraft, takeDraft } = await import('./drafts.js');

const wall = (name, caseId = 'c1') => ({ state: { caseId, name } });
const north = wall('North');
/** A form open on a card, `words` being what is typed in it; `leave` closes it from under the hand. */
function form(words, id = 'bde') {
  const left = leavesDraft(north, id, () => (words ? { part: 'tie', words } : null));
  return { ...left, leave: closing.pop() };
}
beforeEach(() => { takeDraft(north, 'bde'); });

describe('a form left half written', () => {
  it('is given back once, to the card of the wall it was left on', () => {
    form('Ile').leave();
    expect([takeDraft(wall('South'), 'bde'), takeDraft(wall('North', 'c2'), 'bde'), takeDraft(north, 'radko')]).toEqual([null, null, null]);
    expect(takeDraft(north, 'bde')).toEqual({ part: 'tie', words: 'Ile' });
    expect(takeDraft(north, 'bde')).toBe(null);
  });

  it('is not kept once it is filed or given up, nor when nothing is written in it', () => {
    const then = vi.fn();
    const one = form('Ile');
    one.close(then);
    one.leave();
    form('').leave();
    expect(then).toHaveBeenCalledOnce();
    expect(takeDraft(north, 'bde')).toBe(null);
  });

  it('is not kept while it is being filed, and is when the case refuses it', () => {
    const filed = form('Ilen');
    filed.filing();
    filed.leave(); // the new leader took the line it was opened from
    expect(takeDraft(north, 'bde')).toBe(null);
    filed.failed();
    expect(takeDraft(north, 'bde')).toMatchObject({ words: 'Ilen' });
  });
});
