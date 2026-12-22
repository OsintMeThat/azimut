import { describe, expect, it, vi } from 'vitest';
import { SHOWN_TAB, openShown, readShown, showHash } from './showLink.js';

describe('a link that opens a view', () => {
  const target = { view: 'satellite', lat: 36.684, lon: -117.566, zoom: 15 };

  it('says what it opens, and is read back', () => {
    const hash = showHash(target, { caseId: 'case-a' });
    expect(hash.startsWith('#home?')).toBe(true);
    expect(readShown(hash)).toEqual({ caseId: 'case-a', target });
    expect(readShown(showHash(target))).toEqual({ caseId: null, target });
  });

  it('is nothing for any other address', () => {
    for (const hash of ['', '#satellite?ll=1,2', '#home?show=', '#home?show=nope', '#home?show=[1]', '#home?show=null']) {
      expect(readShown(hash)).toBeNull();
    }
    expect(readShown(`#home?show=${encodeURIComponent(JSON.stringify({ view: 'x'.repeat(5000) }))}`)).toBeNull();
  });

  it('opens one tab for every press, and says when the browser refused it', () => {
    const win = { location: { pathname: '/', search: '' }, open: vi.fn(() => ({})) };
    expect(openShown(target, { caseId: 'case-a', win })).toBe(true);
    expect(win.open).toHaveBeenCalledWith(`/${showHash(target, { caseId: 'case-a' })}`, SHOWN_TAB);
    win.open.mockReturnValue(null);
    expect(openShown(target, { win })).toBe(false);
  });
});
