import { beforeEach, describe, expect, it, vi } from 'vitest';

const geolocating = { caseId: null, scene: null };
const dropLead = vi.fn();
vi.mock('../geolocating.svelte.js', () => ({ geolocating, dropLead: (...args) => dropLead(...args) }));
const openMapAt = vi.fn();
vi.mock('../navigate.js', () => ({ openMapAt: (...args) => openMapAt(...args) }));
const caseState = { current: null };
const toast = vi.fn();
vi.mock('../state.svelte.js', () => ({ caseState, toast: (...args) => toast(...args) }));

const { LOOK_ZOOM, crowded, hereKey, leadAction, leadOrOpen, leadsOpen, nearKey, picked, readKey, spotKey } = await import('./spots.js');

beforeEach(() => {
  geolocating.caseId = null;
  geolocating.scene = null;
  caseState.current = { id: 'case-1' };
  dropLead.mockReset();
  openMapAt.mockReset();
  toast.mockReset();
});

describe('the selection’s key', () => {
  it('names a spot or a place one clue short, and reads both back', () => {
    expect(readKey(spotKey(3))).toEqual({ list: 'spots', index: 3 });
    expect(readKey(nearKey(0))).toEqual({ list: 'near', index: 0 });
    // a bare index is a spot
    expect(readKey(2)).toEqual({ list: 'spots', index: 2 });
    expect(readKey(null)).toBeNull();
    expect(readKey('x:1')).toBeNull();
    expect(readKey(-1)).toBeNull();
  });

  it('picks the place in the result, nothing for one it does not hold', () => {
    const result = { spots: [{ lat: 1, lon: 2 }], all_but_one: [{ lat: 3, lon: 4, missing: 'c1' }] };
    expect(picked(result, 's:0')).toEqual({ list: 'spots', index: 0, place: { lat: 1, lon: 2 } });
    expect(picked(result, 'n:0').place.missing).toBe('c1');
    expect(picked(result, 's:4')).toBeNull();
    expect(picked(null, 's:0')).toBeNull();
  });

  it('names a click on the heat by where it landed, picking the place read there once it is', () => {
    const key = hereKey(13.1712345678, -43.8);
    expect(key).toBe('h:13.1712346,-43.8000000');
    expect(readKey(key)).toEqual({ list: 'here', index: 0, at: { lat: 13.1712346, lon: -43.8 } });
    expect(readKey('h:95.0000000,1.0000000')).toBeNull();
    expect(readKey('h:1,2,3')).toBeNull();
    const place = { lat: 13.17, lon: -43.81, here: { lat: 13.1712346, lon: -43.8 } };
    // not read yet, then read there; a place read at another click picks nothing
    expect(picked({ spots: [] }, key)).toBeNull();
    expect(picked({ spots: [], here: place }, key)).toEqual({ list: 'here', index: 0, at: { lat: 13.1712346, lon: -43.8 }, place });
    expect(picked({ spots: [], here: place }, hereKey(13.2, -43.8))).toBeNull();
  });
});

describe('spots crowded on screen', () => {
  it('thins the lesser of two spots too close to keep both numbers, the one picked kept whole', () => {
    const points = [{ x: 100, y: 100 }, { x: 110, y: 105 }, { x: 300, y: 100 }, null, { x: 305, y: 110 }];
    expect([...crowded(points, 26)]).toEqual([1, 4]);
    // the one picked keeps its number, the better one beside it thins
    expect([...crowded(points, 26, 1)].sort()).toEqual([0, 4]);
    expect(crowded([], 26).size).toBe(0);
  });
});

describe('a place beyond the tool', () => {
  it('opens in Satellite while no scene is being geolocated', async () => {
    expect(leadsOpen()).toBe(false);
    expect(leadAction().label).toBe('Open in Satellite');
    expect(await leadOrOpen({ lat: 45, lon: 6, heading: 30 })).toBeNull();
    expect(openMapAt).toHaveBeenCalledWith('satellite', { lat: 45, lon: 6, zoom: LOOK_ZOOM });
    expect(dropLead).not.toHaveBeenCalled();
  });

  it('opens in Satellite when the scene held is another case’s', async () => {
    geolocating.caseId = 'case-2';
    geolocating.scene = { id: 'd1' };
    expect(leadsOpen()).toBe(false);
    await leadOrOpen({ lat: 45, lon: 6 });
    expect(openMapAt).toHaveBeenCalled();
  });

  it('goes on as a lead of the scene held, and says so with a way to it', async () => {
    geolocating.caseId = 'case-1';
    geolocating.scene = { id: 'd1' };
    dropLead.mockResolvedValue({ id: 'l1', n: 3 });
    expect(leadAction().label).toBe('Add as lead');
    expect(await leadOrOpen({ lat: 45, lon: 6, heading: 30 })).toEqual({ id: 'l1', n: 3 });
    expect(dropLead).toHaveBeenCalledWith('case-1', { lat: 45, lon: 6 });
    expect(openMapAt).not.toHaveBeenCalled();
    const [message, kind, , action] = toast.mock.calls[0];
    expect([message, kind, action.label]).toEqual(['Lead 3 added to the scene', 'ok', 'Show']);
    action.onClick();
    expect(openMapAt).toHaveBeenCalledWith('satellite', { lat: 45, lon: 6, zoom: LOOK_ZOOM });
  });

  it('says a lead it could not add', async () => {
    geolocating.caseId = 'case-1';
    geolocating.scene = { id: 'd1' };
    dropLead.mockRejectedValue(new Error('offline'));
    expect(await leadOrOpen({ lat: 45, lon: 6 })).toBeNull();
    expect(toast).toHaveBeenCalledWith('Could not add the lead: offline', 'danger');
  });

  it('does nothing for a place with no position', async () => {
    expect(await leadOrOpen({ lat: Number.NaN, lon: 6 })).toBeNull();
    expect(await leadOrOpen(null)).toBeNull();
    expect(openMapAt).not.toHaveBeenCalled();
  });
});
