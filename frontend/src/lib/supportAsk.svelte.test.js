// @vitest-environment happy-dom
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { ASK_DELAY_MS, THANKS_MS, localDay } from './supportAsk.js';

vi.mock('./api.js', () => ({ api: { get: vi.fn(), put: vi.fn() } }));

const VERSION = '0.3.5';
const TODAY = new Date(2026, 11, 22, 15, 0);

// A page just loaded, each time: the module keeps what it asked this page.
let card, state, api, unhost, disk;
beforeEach(async () => {
  vi.useFakeTimers();
  vi.setSystemTime(TODAY);
  vi.resetModules();
  card = await import('./supportAsk.svelte.js');
  state = await import('./state.svelte.js');
  ({ api } = await import('./api.js'));
  api.get.mockReset();
  api.put.mockReset();
  // settings.json, where what each tab sends is laid over what is there
  disk = null;
  api.get.mockImplementation(async () => ({ support_ask: disk ?? state.prefs.supportAsk }));
  api.put.mockImplementation(async (_, body) => {
    disk = { ...(disk ?? state.prefs.supportAsk), ...body.support_ask };
  });
  state.appInfo.version = VERSION;
  state.prefs.supportAsk = { days: 3, last_day: '2026-12-22', asked: '', asked_day: '', quiet_day: '', quiet_until: '' };
  unhost = card.hostSupportCard();
});
afterEach(() => {
  unhost?.();
  document.body.innerHTML = '';
  vi.useRealTimers();
});

const sent = () => api.put.mock.calls.map(([, body]) => body.support_ask);

describe('the moment the card asks', () => {
  it('comes a moment after finished work, and says so on disk', async () => {
    card.workDone();
    expect(card.supportCard.open).toBe(false);
    await vi.advanceTimersByTimeAsync(ASK_DELAY_MS);
    expect(card.supportCard.open).toBe(true);
    expect(state.prefs.supportAsk).toMatchObject({ asked: VERSION, asked_day: '2026-12-22' });
    expect(sent().at(-1)).toMatchObject({ asked: VERSION });
  });

  it('asks once a page, however much work is finished', async () => {
    card.workDone();
    card.workDone();
    await vi.advanceTimersByTimeAsync(ASK_DELAY_MS);
    card.answerLater();
    // an older answer to another save hands back the memory from before the card asked
    state.prefs.supportAsk = { ...state.prefs.supportAsk, asked: '', asked_day: '' };
    card.workDone();
    await vi.advanceTimersByTimeAsync(ASK_DELAY_MS * 2);
    expect(card.supportCard.open).toBe(false);
    expect(sent()).toHaveLength(1);
  });

  it('stays away before the settings are read, and before the third day', async () => {
    state.prefs.supportAsk = null;
    card.workDone();
    state.prefs.supportAsk = { days: 2, last_day: '2026-12-22' };
    card.workDone();
    await vi.advanceTimersByTimeAsync(ASK_DELAY_MS * 2);
    expect(card.supportCard.open).toBe(false);
    expect(api.put).not.toHaveBeenCalled();
  });

  it('never comes over a dialog, and the moment is not spent', async () => {
    document.body.innerHTML = '<div role="dialog" aria-modal="true"></div>';
    card.workDone();
    await vi.advanceTimersByTimeAsync(ASK_DELAY_MS);
    expect(card.supportCard.open).toBe(false);
    expect(api.put).not.toHaveBeenCalled();
    document.body.innerHTML = '';
    card.workDone();
    await vi.advanceTimersByTimeAsync(ASK_DELAY_MS);
    expect(card.supportCard.open).toBe(true);
  });

  it("never comes over What's new or the update pop-up", async () => {
    state.uiState.onboarding = { kind: 'news' };
    card.workDone();
    await vi.advanceTimersByTimeAsync(ASK_DELAY_MS);
    state.uiState.onboarding = null;
    state.updateState.show = true;
    card.workDone();
    await vi.advanceTimersByTimeAsync(ASK_DELAY_MS);
    state.updateState.show = false;
    expect(card.supportCard.open).toBe(false);
  });

  it('asks nothing where the top bar is not on screen', async () => {
    unhost();
    unhost = null;
    card.workDone();
    await vi.advanceTimersByTimeAsync(ASK_DELAY_MS);
    expect(card.supportCard.open).toBe(false);
  });

  it('waits while a tool holds the full screen, where the card would not be seen', async () => {
    Object.defineProperty(document, 'fullscreenElement', { configurable: true, value: document.body });
    card.workDone();
    await vi.advanceTimersByTimeAsync(ASK_DELAY_MS);
    delete document.fullscreenElement;
    expect(card.supportCard.open).toBe(false);
    expect(api.put).not.toHaveBeenCalled();
    card.workDone();
    await vi.advanceTimersByTimeAsync(ASK_DELAY_MS);
    expect(card.supportCard.open).toBe(true);
  });

  it('goes with the top bar, and does not come back with it', async () => {
    card.workDone();
    await vi.advanceTimersByTimeAsync(ASK_DELAY_MS);
    unhost();
    unhost = card.hostSupportCard();
    expect(card.supportCard.open).toBe(false);
  });

  it('asks nothing when the settings cannot be read again', async () => {
    api.get.mockRejectedValue(new Error('gone'));
    card.workDone();
    await vi.advanceTimersByTimeAsync(ASK_DELAY_MS);
    expect(card.supportCard.open).toBe(false);
    expect(api.put).not.toHaveBeenCalled();
  });

  it('never throws into the save that called it', async () => {
    api.put.mockImplementation(() => {
      throw new Error('disk gone');
    });
    expect(() => card.workDone()).not.toThrow();
    await expect(vi.advanceTimersByTimeAsync(ASK_DELAY_MS)).resolves.not.toThrow();
    expect(card.supportCard.open).toBe(true);
    state.prefs.supportAsk = 'garbage';
    expect(() => card.noteDayOfUse()).not.toThrow();
    expect(() => card.noteQuietDay()).not.toThrow();
  });
});

describe('the two answers', () => {
  beforeEach(async () => {
    card.workDone();
    await vi.advanceTimersByTimeAsync(ASK_DELAY_MS);
  });

  it('Support thanks, keeps a year of quiet and goes home', async () => {
    card.answerSupport();
    expect(card.supportCard).toMatchObject({ open: true, thanked: true });
    expect(state.prefs.supportAsk.quiet_until).toBe('2027-12-22');
    expect(sent().at(-1)).toMatchObject({ quiet_until: '2027-12-22' });
    await vi.advanceTimersByTimeAsync(THANKS_MS);
    expect(card.supportCard).toMatchObject({ open: false, thanked: false });
  });

  it('Later goes home at once and keeps nothing more', () => {
    const before = api.put.mock.calls.length;
    card.answerLater();
    expect(card.supportCard.open).toBe(false);
    expect(api.put.mock.calls.length).toBe(before);
  });
});

describe('two tabs on one workspace', () => {
  it('asks once, and leaves the year another tab was given', async () => {
    disk = { ...state.prefs.supportAsk, asked: VERSION, asked_day: '2026-12-22', quiet_until: '2027-12-22' };
    card.workDone();
    await vi.advanceTimersByTimeAsync(ASK_DELAY_MS);
    expect(card.supportCard.open).toBe(false);
    expect(disk.quiet_until).toBe('2027-12-22');
  });

  it('sends only what it changed, never the rest as it read it', () => {
    card.noteQuietDay();
    expect(sent()).toEqual([{ quiet_day: '2026-12-22' }]);
  });
});

describe('the days it counts', () => {
  it('counts the day in a tab left open since another', () => {
    state.prefs.supportAsk = { ...state.prefs.supportAsk, days: 1, last_day: '2026-12-21' };
    card.workDone();
    expect(sent()).toEqual([{ days: 2, last_day: '2026-12-22' }]);
  });

  it('counts a day of use once, and waits for the settings', () => {
    state.prefs.supportAsk = { ...state.prefs.supportAsk, last_day: '2026-12-21' };
    card.noteDayOfUse();
    card.noteDayOfUse();
    expect(state.prefs.supportAsk).toMatchObject({ days: 4, last_day: localDay(TODAY) });
    expect(api.put).toHaveBeenCalledOnce();
    state.prefs.supportAsk = null;
    card.noteDayOfUse();
    expect(state.prefs.supportAsk).toBe(null);
  });

  it("keeps the card away on the day the update pop-up or What's new showed", async () => {
    card.noteQuietDay();
    card.noteQuietDay();
    expect(api.put).toHaveBeenCalledOnce();
    card.workDone();
    await vi.advanceTimersByTimeAsync(ASK_DELAY_MS);
    expect(card.supportCard.open).toBe(false);
  });
});
