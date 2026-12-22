// @vitest-environment happy-dom
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

/** The page beside the panel, for a plugin: asked for from the extension, never read otherwise. */

const { get } = vi.hoisted(() => ({ get: vi.fn() }));
vi.mock('../api.js', () => ({ api: { get } }));

const { ALLOW_MS, CANCELLED, CAPTURE_MS, READ_MS, allowPage, capturePage, dropCapture, readPage, takePut } = await import('./page.js');

const EXT = 'moz-extension://3f2a';
const tab = (fields = {}) => ({
  azimut: 'note-tab', v: 1, access: 'open', url: 'https://example.org/a', title: 'A page', selection: '', post: false, map: false, ...fields,
});

let win;
let listeners;
/** The extension's page: what it hears, and what it answers. */
let answer;

beforeEach(() => {
  vi.useFakeTimers();
  get.mockReset();
  listeners = new Set();
  answer = () => null;
  const parent = {
    postMessage: vi.fn((message) => {
      const said = answer(message);
      if (said) for (const fn of [...listeners]) fn({ source: parent, origin: EXT, data: said });
    }),
  };
  win = {
    parent,
    addEventListener: (_, fn) => listeners.add(fn),
    removeEventListener: (_, fn) => listeners.delete(fn),
  };
});
afterEach(() => {
  dropCapture('the test ended');
  vi.useRealTimers();
});

describe('readPage', () => {
  it('answers what the tab in front is, and stops listening', async () => {
    answer = (message) => (message.azimut === 'note-tab-ask' ? tab({ post: true, selection: 'around noon' }) : null);
    get.mockResolvedValue({ site: null });
    expect(await readPage({ win })).toEqual({
      access: 'open', url: 'https://example.org/a', title: 'A page', selection: 'around noon', post: true, map: false, place: null,
    });
    expect(listeners.size).toBe(0);
  });

  it('reads a map page\'s place from its address alone', async () => {
    const url = 'https://www.google.com/maps/@36.684,-117.566,15z';
    answer = () => tab({ url, map: true });
    get.mockResolvedValue({ site: 'google', lat: 36.684, lon: -117.566, zoom: 15 });
    expect((await readPage({ win })).place).toEqual({ site: 'google', lat: 36.684, lon: -117.566, zoom: 15 });
    expect(get).toHaveBeenCalledWith(`/api/satellite/link?url=${encodeURIComponent(url)}`);
    get.mockRejectedValue(new Error('gone'));
    expect(await readPage({ win })).toMatchObject({ map: true, place: null });
  });

  it('knows a map the extension does not, which learns them only once paired', async () => {
    answer = () => tab({ url: 'https://www.google.com/maps/@36.684,-117.566,15z', map: false });
    get.mockResolvedValue({ site: 'google', lat: 36.684, lon: -117.566, zoom: 15 });
    expect(await readPage({ win })).toMatchObject({ map: true, place: { lat: 36.684 } });
  });

  it('asks the app nothing of a tab that is closed or no page', async () => {
    for (const access of ['closed', 'none']) {
      answer = () => tab({ access, url: '' });
      expect(await readPage({ win })).toMatchObject({ access, place: null });
    }
    expect(get).not.toHaveBeenCalled();
  });

  it('counts as closed when the extension does not answer', async () => {
    const read = readPage({ win });
    await vi.advanceTimersByTimeAsync(READ_MS);
    expect(await read).toMatchObject({ access: 'closed', url: '', place: null });
    expect(listeners.size).toBe(0);
  });

  it('counts as closed with no extension around it', async () => {
    const alone = { addEventListener() {}, removeEventListener() {} };
    alone.parent = alone;
    expect(await readPage({ win: alone })).toMatchObject({ access: 'closed' });
  });
});

describe('allowPage', () => {
  it('asks the permission and waits for the page it opens', async () => {
    const asked = allowPage({ win });
    expect(win.parent.postMessage).toHaveBeenCalledWith({ azimut: 'note-tab-run', v: 1, action: 'allow' }, '*');
    await vi.advanceTimersByTimeAsync(READ_MS * 4);
    for (const fn of [...listeners]) fn({ source: win.parent, origin: EXT, data: tab() });
    expect(await asked).toMatchObject({ access: 'open', url: 'https://example.org/a' });
  });

  it('is closed once the question stayed open too long', async () => {
    const asked = allowPage({ win });
    await vi.advanceTimersByTimeAsync(ALLOW_MS);
    expect(await asked).toMatchObject({ access: 'closed' });
  });
});

describe('capturePage', () => {
  const put = { id: 'put-1', action: 'picture', url: 'https://maps.example/', title: 'A map', text: '', entityId: 'e_1' };

  it('takes the picture filed for it, with its path in the case', async () => {
    get.mockResolvedValue({ entity: { attrs: { path: 'captures/map.png' } } });
    const asked = capturePage({ caseId: 'case-a', win });
    expect(win.parent.postMessage).toHaveBeenCalledWith({ azimut: 'note-tab-run', v: 1, action: 'capture' }, '*');
    expect(takePut(put)).toBe(true);
    expect(await asked).toEqual({ filed: true, entityId: 'e_1', path: 'captures/map.png', title: 'A map', url: 'https://maps.example/' });
    expect(get).toHaveBeenCalledWith('/api/cases/case-a/entities/e_1/chain');
    // the next one is the note's again
    expect(takePut(put)).toBe(false);
  });

  it('leaves to the note a put it did not ask for, and any that is not a picture', () => {
    expect(takePut(put)).toBe(false);
    void capturePage({ caseId: 'case-a', win });
    expect(takePut({ ...put, action: 'quote' })).toBe(false);
  });

  it('ends when the extension says so: called off, or why it could not be captured', async () => {
    const say = (error) => { for (const fn of [...listeners]) fn({ source: win.parent, origin: EXT, data: { azimut: 'note-capture-off', v: 1, error } }); };
    const off = capturePage({ caseId: 'case-a', win });
    say('');
    expect(await off).toEqual({ filed: false, reason: CANCELLED });
    // the next picture is the note's again, and nothing listens
    expect(takePut(put)).toBe(false);
    expect(listeners.size).toBe(0);
    const failed = capturePage({ caseId: 'case-a', win });
    say('Azimut did not answer.');
    expect(await failed).toEqual({ filed: false, reason: 'Azimut did not answer.' });
  });

  it('is given up in time, by another one, or with the tab', async () => {
    const late = capturePage({ caseId: 'case-a', win });
    await vi.advanceTimersByTimeAsync(CAPTURE_MS);
    expect(await late).toEqual({ filed: false, reason: 'no area was drawn' });
    const first = capturePage({ caseId: 'case-a', win });
    const second = capturePage({ caseId: 'case-a', win });
    expect((await first).filed).toBe(false);
    dropCapture('the note was opened');
    expect(await second).toEqual({ filed: false, reason: 'the note was opened' });
    expect(takePut(put)).toBe(false);
  });
});
