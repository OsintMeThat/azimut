// @vitest-environment happy-dom
/**
 * `host.map.capture`: a tilted view checked, Satellite opened and handed the camera
 * through its seat, and the answer said as filed or refused, never thrown.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

vi.mock('../api.js', () => ({ api: { get: vi.fn(), post: vi.fn(), put: vi.fn(), patch: vi.fn(), del: vi.fn() } }));

const { captureView, checkedView, landedOn, sameView, seatViewCapture, until, VIEW_LIMITS } = await import('./capture.js');
const { caseState, uiState } = await import('../state.svelte.js');
const { joinOverlays } = await import('../overlayStack.js');

const VIEW = { lat: 12.58, lon: 43.33, zoom: 16.5, bearing: 270, pitch: 60, provider: 'esri-world-imagery', caseId: 'c1' };
let unseat = () => {};

beforeEach(() => {
  caseState.current = { id: 'c1', name: 'Port watch' };
  uiState.tool = 'overview';
});
afterEach(() => {
  unseat();
  unseat = () => {};
  vi.useRealTimers();
});

describe('the camera asked for', () => {
  it('takes a camera leaning over the relief, a frame of 1200 by 675 unless said', () => {
    expect(checkedView(VIEW)).toEqual({ view: { ...VIEW, width: 1200, height: 675 } });
    expect(checkedView({ ...VIEW, bearing: -90, provider: undefined, caseId: undefined }).view).toMatchObject({
      bearing: 270, provider: null, caseId: null,
    });
  });

  it('refuses what it cannot draw, saying what it takes', () => {
    const wrong = [
      [{ ...VIEW, lat: 91 }, 'no point to look at'],
      [{ ...VIEW, lon: 'east' }, 'no point to look at'],
      [{ ...VIEW, zoom: 25 }, `a zoom from ${VIEW_LIMITS.zoomMin} to ${VIEW_LIMITS.zoomMax}`],
      [{ ...VIEW, pitch: 0 }, 'a flat view is stitched from tiles'],
      [{ ...VIEW, pitch: 90 }, 'a flat view is stitched from tiles'],
      [{ ...VIEW, bearing: 'north' }, 'a bearing in degrees'],
      [{ ...VIEW, width: 50 }, 'pixels a side'],
      [{ ...VIEW, height: 600.5 }, 'pixels a side'],
      [{ ...VIEW, provider: '' }, 'an imagery source by its id'],
      [{ ...VIEW, caseId: 3 }, 'a case by its id'],
      [undefined, 'no point to look at'],
    ];
    for (const [ask, words] of wrong) expect(checkedView(ask).reason).toContain(words);
  });
});

describe('the view filed', () => {
  it('opens Satellite, hands it the camera and answers where the capture went', async () => {
    const seat = vi.fn(async () => ({ path: 'media/sat_1.png', entity: { id: 'e1' }, reused: false }));
    unseat = seatViewCapture(seat);
    const moved = vi.fn();
    const answer = await captureView(VIEW, { moved });
    expect(answer).toEqual({ filed: true, path: 'media/sat_1.png', entity: 'e1', reused: false });
    expect(uiState.tool).toBe('satellite');
    expect(moved).toHaveBeenCalledTimes(1);
    expect(seat).toHaveBeenCalledWith({ ...VIEW, width: 1200, height: 675, before: null });
  });

  it('hands on the case it checked and the plugin\'s last word', async () => {
    const seat = vi.fn(async () => ({ path: 'media/sat_1.png', entity: { id: 'e1' } }));
    unseat = seatViewCapture(seat);
    const before = async () => true;
    await captureView({ ...VIEW, caseId: undefined }, { before });
    expect(seat.mock.calls[0][0]).toMatchObject({ caseId: 'c1', before });
  });

  it('waits for Satellite to seat its capture as it opens', async () => {
    const seat = vi.fn(async () => ({ path: 'media/sat_2.png', entity: { id: 'e2' } }));
    setTimeout(() => (unseat = seatViewCapture(seat)), 150);
    expect(await captureView(VIEW)).toMatchObject({ filed: true, entity: 'e2' });
  });

  it('says why nothing was filed, and never throws', async () => {
    unseat = seatViewCapture(async () => {
      throw new Error('The map was moved meanwhile, so nothing was filed');
    });
    expect(await captureView(VIEW)).toEqual({ filed: false, reason: 'The map was moved meanwhile, so nothing was filed' });
    unseat();
    unseat = seatViewCapture(async () => ({ path: 'media/sat_3.png' }));
    expect(await captureView(VIEW)).toEqual({ filed: false, reason: 'the capture was filed, but could not be found' });
    unseat();
    expect(await captureView(VIEW, { wait: 50 })).toEqual({ filed: false, reason: 'the map did not open' });
  });

  it('files only in the case the plugin means, and moves nothing under a dialog', async () => {
    const seat = vi.fn(async () => ({ path: 'media/sat_4.png', entity: { id: 'e4' } }));
    unseat = seatViewCapture(seat);
    caseState.current = { id: 'c2', name: 'Other' };
    expect(await captureView(VIEW)).toEqual({ filed: false, reason: 'another case is open' });
    caseState.current = null;
    expect(await captureView(VIEW)).toEqual({ filed: false, reason: 'no case is open' });
    caseState.current = { id: 'c1', name: 'Port watch' };
    const leave = joinOverlays({}, () => {});
    expect(await captureView(VIEW)).toEqual({ filed: false, reason: 'a dialog is open' });
    leave();
    expect(await captureView({ ...VIEW, pitch: 0 })).toMatchObject({ filed: false });
    expect(uiState.tool).toBe('overview');
    expect(seat).not.toHaveBeenCalled();
  });

  it('takes back only its own seat', async () => {
    const first = seatViewCapture(async () => ({}));
    unseat = seatViewCapture(async () => ({ path: 'media/sat_5.png', entity: { id: 'e5' } }));
    first();
    expect(await captureView(VIEW, { wait: 50 })).toMatchObject({ filed: true, entity: 'e5' });
  });
});

describe('the camera still where it stood', () => {
  it('takes what the engine rounds, across the date line and north too', () => {
    expect(sameView(VIEW, { ...VIEW, lat: 12.58001, zoom: 16.52, pitch: 61 })).toBe(true);
    expect(sameView({ ...VIEW, lon: 180, bearing: 0 }, { ...VIEW, lon: -180, bearing: 359.5 })).toBe(true);
  });

  it('refuses a map moved, turned, leant or zoomed, however little that is in degrees', () => {
    // about 60 metres at zoom 16.5, a quarter of the frame
    for (const moved of [{ lat: 12.5806 }, { lon: 43.3306 }, { bearing: 280 }, { pitch: 50 }, { zoom: 15 }]) {
      expect(sameView(VIEW, { ...VIEW, ...moved }), JSON.stringify(moved)).toBe(false);
    }
  });
});

describe('a camera set over the relief', () => {
  it('shows what was asked leaning less, or with its middle a little nearer', () => {
    expect(landedOn(VIEW, { ...VIEW, pitch: 42 })).toBe(true);
    expect(landedOn(VIEW, { ...VIEW, lat: 12.5806, zoom: 16.9 })).toBe(true);
  });

  it('does not, far from the point, turned away, leaning more or not at all', () => {
    for (const other of [{ lat: 12.585 }, { zoom: 14 }, { bearing: 280 }, { pitch: 70 }, { pitch: 0 }]) {
      expect(landedOn(VIEW, { ...VIEW, ...other }), JSON.stringify(other)).toBe(false);
    }
  });
});

describe('until', () => {
  it('answers as soon as the test holds, or false once the time is up', async () => {
    let ready = false;
    setTimeout(() => (ready = true), 30);
    expect(await until(() => ready, 1000, 10)).toBe(true);
    expect(await until(() => false, 30, 10)).toBe(false);
  });
});
