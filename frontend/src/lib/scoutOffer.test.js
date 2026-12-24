import { describe, expect, it } from 'vitest';
import { BUBBLE, REST, cardPlace, kept, landed, readPlace, scoutStands, writePlace } from './scoutOffer.js';

const VIEW = { width: 1000, height: 800 };
const store = (held = {}) => ({ getItem: (key) => held[key] ?? null, setItem: (key, value) => { held[key] = value; }, held });
const scout = (extra = {}) => ({ list: [{ id: 'scout', version: '0.16.0+public', loaded: false, ...extra }], failed: {} });

describe('why Scout is not on', () => {
  it('is absent, off, waiting for a restart or broken, and nothing once it runs', () => {
    expect(scoutStands({ list: [{ id: 'hello', loaded: true }], failed: {} })).toEqual({ state: 'absent' });
    expect(scoutStands(scout())).toEqual({ state: 'off', version: '0.16.0+public' });
    expect(scoutStands(scout({ restart: true, error: 'x' })).state).toBe('restart');
    expect(scoutStands(scout({ error: 'a file changed' }))).toMatchObject({ state: 'broken', why: 'a file changed' });
    expect(scoutStands({ ...scout({ loaded: true }), failed: { scout: 'its UI took too long' } }).state).toBe('broken');
    expect(scoutStands(scout({ loaded: true }))).toBeNull();
  });
});

describe('where the bubble stands', () => {
  it('starts in the bottom right corner and comes back where it was left', () => {
    const corner = { left: 1000 - BUBBLE - REST, top: 800 - BUBBLE - REST };
    expect(readPlace(VIEW, store())).toEqual(corner);
    const kept = store();
    writePlace({ left: 20, top: 300 }, VIEW, kept);
    // the key and the shape Scout's own bubble reads
    expect(JSON.parse(kept.held['azimut.scout.bubble'])).toEqual({ right: 924, bottom: 444 });
    expect(readPlace(VIEW, kept)).toEqual({ left: 20, top: 300 });
  });

  it('stays in a smaller window, and in the corner when what was kept is unreadable', () => {
    const far = store({ 'azimut.scout.bubble': JSON.stringify({ right: 900, bottom: 700 }) });
    const place = readPlace({ width: 400, height: 300 }, far);
    expect(place).toEqual({ left: 6, top: 6 });
    expect(readPlace(VIEW, store({ 'azimut.scout.bubble': '{' })).left).toBe(1000 - BUBBLE - REST);
    const shut = { getItem() { throw new Error('denied'); }, setItem() { throw new Error('denied'); } };
    expect(readPlace(VIEW, shut).left).toBe(1000 - BUBBLE - REST);
    expect(() => writePlace({ left: 0, top: 0 }, VIEW, shut)).not.toThrow();
  });

  it('lands against the nearest side when let go of', () => {
    expect(landed({ left: 300, top: 400 }, VIEW)).toEqual({ left: REST, top: 400 });
    expect(landed({ left: 600, top: 790 }, VIEW)).toEqual({ left: 1000 - BUBBLE - REST, top: 800 - BUBBLE - REST });
    expect(kept({ left: -50, top: 5000 }, VIEW)).toEqual({ left: 6, top: 800 - BUBBLE - 6 });
  });

  it('opens its card on the side with room', () => {
    expect(cardPlace({ left: 924, top: 724 }, VIEW)).toMatchObject({ left: 'auto', right: '20px', top: 'auto', bottom: '88px', room: 704 });
    expect(cardPlace({ left: 20, top: 20 }, VIEW)).toMatchObject({ left: '20px', right: 'auto', top: '88px', bottom: 'auto' });
  });
});
