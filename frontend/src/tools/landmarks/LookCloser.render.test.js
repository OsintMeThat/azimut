// @vitest-environment happy-dom
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { flushSync, mount, tick, unmount } from 'svelte';

/**
 * Look closer, as far as a page without WebGL sees it: what it asks the route, the cards it lays,
 * the keys and presses that answer them, and what each answer sends to the store. The map is the
 * engine's and is not asserted here beyond what is laid on it.
 */

vi.mock('../satellite/MapSurface.svelte', () => import('./MapSurface.stub.svelte'));

const PROVIDERS = [{ id: 'esri-world-imagery', label: 'Esri World Imagery', imagery: true, attribution: 'Esri, Vantor, Earthstar Geographics' }];
vi.mock('../../lib/api.js', () => ({
  api: {
    get: vi.fn(async (path) => (path === '/api/satellite/providers' ? PROVIDERS : path === '/api/settings' ? { usage: {}, month: '2026-12' } : {})),
    post: vi.fn(async () => ({})),
    put: vi.fn(),
    patch: vi.fn(),
    del: vi.fn(),
  },
}));

const surfaces = [];
vi.mock('../../lib/map/surface.js', () => ({
  createSurface: vi.fn(() => {
    const surface = { set: vi.fn(), patch: vi.fn(), clear: vi.fn(), destroy: vi.fn() };
    surfaces.push(surface);
    return surface;
  }),
}));

const { stubMap } = await import('./MapSurface.stub.svelte');
const { liveProps } = await import('./MapProps.fixture.svelte.js');
const { default: LookCloser } = await import('./LookCloser.svelte');
const { cardBounds, FRAME_CHECK } = await import('../../lib/landmarks/closer.js');
const { layAt } = await import('../../lib/landmarks/above/pattern.js');

const CLUES = [
  { id: 'r', kind: 'road', bearing: -20, slack: 3, band: 'near', seen: true },
  { id: 't', kind: 'tower', bearing: 5, slack: 3, band: 'mid', seen: true },
  { id: 'b', kind: 'buildings', bearing: 12, slack: 3, band: 'near', seen: true },
];
const SPOTS = [
  { lat: 13.6, lon: 44.0, heading: 212, matched: 2, of: 3, clues: [{ id: 'r', state: 'found' }, { id: 't', state: 'unknown' }, { id: 'b', state: 'found' }] },
  { lat: 13.61, lon: 44.01, heading: 90, matched: 1, of: 3, clues: [{ id: 'r', state: 'against' }, { id: 't', state: 'unknown' }, { id: 'b', state: 'found' }] },
];

const box = (s, w) => [s, w, s + 0.01, w + 0.01];
const card = (spot, clue, s, w) => ({
  spot,
  clue,
  polygon: [[s, w], [s + 0.01, w], [s + 0.01, w + 0.01]],
  centre: [s + 0.005, w + 0.005],
  bbox: box(s, w),
  zoom: 15,
  reach_m: [150, 4000],
  azimuth: 200,
  shape: null,
});
const ANSWER = {
  cards: [card(0, 't', 13.59, 43.98), card(1, 't', 13.6, 44.02), card(1, 'r', 13.61, 44.02)],
  left_out: [],
  more: 0,
};

let app = null;
let props = null;
let load = null;
let setCheck = null;
let onclose = null;

/** The map under the façade, as far as an image laid on it needs one. */
function fakeMap() {
  const layers = [{ id: 'sfc-1-line' }];
  const sources = {};
  return {
    layers,
    sources,
    getStyle: () => ({ layers }),
    getLayer: (id) => layers.find((layer) => layer.id === id),
    getSource: (id) => sources[id],
    addSource: vi.fn((id, spec) => (sources[id] = { ...spec, updateImage: vi.fn() })),
    addLayer: vi.fn((spec) => layers.unshift({ id: spec.id })),
    removeLayer: vi.fn((id) => layers.splice(layers.findIndex((layer) => layer.id === id), 1)),
    removeSource: vi.fn((id) => delete sources[id]),
    setLayoutProperty: vi.fn(),
    setPaintProperty: vi.fn(),
  };
}

function fakeEngine() {
  return { fitBounds: vi.fn(), resize: vi.fn(), getZoom: () => 15, setView: vi.fn(), impl: fakeMap() };
}

async function show(extra = {}, answer = ANSWER) {
  load = vi.fn(async () => answer);
  setCheck = vi.fn((spot, clue, verdict) => {
    // as the store keeps them: one check per clue and place, none once taken back
    props.checks = [...props.checks.filter((one) => !(one.clue === clue && one.lat === spot.lat && one.lon === spot.lon)), ...(verdict ? [{ lat: spot.lat, lon: spot.lon, clue, verdict }] : [])];
  });
  onclose = vi.fn();
  stubMap.engine = fakeEngine();
  props = liveProps({ spots: SPOTS, clues: CLUES, checks: [], setCheck: (...args) => setCheck(...args), onclose: () => onclose(), load: (...args) => load(...args), ...extra });
  const target = document.createElement('div');
  document.body.append(target);
  app = mount(LookCloser, { target, props });
  flushSync();
  await settle();
}

async function settle() {
  for (let i = 0; i < 4; i += 1) {
    await tick();
    await Promise.resolve();
  }
  flushSync();
}

const sheet = () => document.querySelector('.lc');
const text = () => sheet()?.textContent.replace(/\s+/g, ' ') ?? '';
const cards = () => [...document.querySelectorAll('.lc .cc')];
const progress = () => document.querySelector('.lc-progress')?.textContent.trim();
const press = (key, init = {}) => {
  window.dispatchEvent(new KeyboardEvent('keydown', { key, bubbles: true, cancelable: true, ...init }));
  flushSync();
};
const button = (label) => [...document.querySelectorAll('.lc button')].find((one) => one.textContent.replace(/\s+/g, ' ').trim().startsWith(label));

beforeEach(() => {
  surfaces.length = 0;
});

afterEach(() => {
  if (app) unmount(app);
  app = null;
  document.body.innerHTML = '';
});

describe('Look closer', () => {
  it('asks the route once for every clue, those the map could not settle first, best places first', async () => {
    await show();
    expect(load).toHaveBeenCalledTimes(1);
    expect(load.mock.calls[0][0]).toEqual({
      clues: CLUES,
      spots: [
        { lat: 13.6, lon: 44.0, heading: 212, ids: ['t', 'r', 'b'] },
        { lat: 13.61, lon: 44.01, heading: 90, ids: ['t', 'r', 'b'] },
      ],
    });
  });

  it('asks only the clue a place one short was opened on', async () => {
    const short = [{ lat: 13.63, lon: 44.03, heading: 40, missing: 't', ids: ['t'] }];
    await show({ spots: short }, { cards: [card(0, 't', 13.63, 44.03)], left_out: [], more: 0 });
    expect(load.mock.calls[0][0].spots).toEqual([{ lat: 13.63, lon: 44.03, heading: 40, ids: ['t'] }]);
    expect(cards()).toHaveLength(1);
  });

  it('lays a card per place and clue, by place, from the free imagery, and starts on the first', async () => {
    await show();
    expect(cards()).toHaveLength(3);
    expect([...document.querySelectorAll('.lc-spot')].map((one) => one.textContent.replace(/\s+/g, ' ').trim())).toEqual([
      '1 Spot 1, facing 212° SW',
      '2 Spot 2, facing 90° E',
    ]);
    expect(cards()[0].getAttribute('aria-current')).toBe('true');
    const tiles = [...cards()[0].querySelectorAll('img')];
    expect(tiles.length).toBeGreaterThan(0);
    expect(tiles.every((img) => img.getAttribute('src').startsWith('/api/tiles/esri-world-imagery/15/'))).toBe(true);
    expect(tiles.every((img) => img.getAttribute('loading') === 'lazy')).toBe(true);
    expect(cards()[0].querySelector('polygon.cc-outline')).not.toBeNull();
    expect(progress()).toBe('1 of 3');
    expect(text()).toContain('Do you see the tower in the outline?');
    expect(text()).toContain('Spot 1, facing 212° SW · 150 m to 4 km away');
    expect(text()).toContain('Pictures: Esri, Vantor, Earthstar Geographics');
  });

  it('draws the card on show on the map and frames it', async () => {
    await show();
    const [layer] = surfaces;
    const laid = layer.set.mock.calls.at(-1)[0];
    expect(laid.map((shape) => shape.id)).toEqual(['ray', 'casing', 'outline', 'spot']);
    expect(laid.find((shape) => shape.id === 'outline').points[0]).toEqual({ lat: 13.59, lon: 43.98 });
    expect(stubMap.engine.fitBounds).toHaveBeenLastCalledWith(cardBounds(ANSWER.cards[0]), { padding: 36 });
    press('ArrowRight');
    expect(stubMap.engine.fitBounds).toHaveBeenLastCalledWith(cardBounds(ANSWER.cards[1]), { padding: 36 });
    expect(stubMap.engine.fitBounds).toHaveBeenCalledTimes(2);
  });

  it('answers with Y and N through the store and moves on; → skips, ← goes back', async () => {
    await show();
    press('y');
    expect(setCheck).toHaveBeenCalledWith(SPOTS[0], 't', 'yes');
    expect(progress()).toBe('2 of 3');
    expect(cards()[0].classList.contains('yes')).toBe(true);
    press('ArrowRight');
    expect(setCheck).toHaveBeenCalledTimes(1);
    expect(progress()).toBe('3 of 3');
    expect(text()).toContain('Do you see the road in the outline?');
    press('ArrowLeft');
    expect(progress()).toBe('2 of 3');
    press('N');
    expect(setCheck).toHaveBeenLastCalledWith(SPOTS[1], 't', 'no');
    expect(cards()[1].classList.contains('no')).toBe(true);
    expect(document.querySelector('.lc-tally').textContent).toBe('1 yes · 1 no');
  });

  it('says when every card is looked at', async () => {
    await show();
    press('y');
    press('n');
    press('ArrowRight');
    expect(text()).toContain('All looked at.');
    expect(text()).toContain('1 yes, 1 no, 1 left open.');
    press('y');
    expect(setCheck).toHaveBeenCalledTimes(2);
    expect(button('Yes').disabled).toBe(true);
  });

  it('answers with the buttons too, and takes an answer back', async () => {
    await show();
    button('No').click();
    flushSync();
    expect(setCheck).toHaveBeenLastCalledWith(SPOTS[0], 't', 'no');
    cards()[0].click();
    flushSync();
    expect(progress()).toBe('1 of 3');
    button('Clear').click();
    flushSync();
    expect(setCheck).toHaveBeenLastCalledWith(SPOTS[0], 't', null);
    expect(cards()[0].classList.contains('no')).toBe(false);
  });

  it('leaves keys alone while a field is typed in or a modifier is held', async () => {
    await show();
    const field = document.createElement('input');
    document.body.append(field);
    field.dispatchEvent(new KeyboardEvent('keydown', { key: 'y', bubbles: true, cancelable: true }));
    press('y', { ctrlKey: true });
    flushSync();
    expect(setCheck).not.toHaveBeenCalled();
    expect(progress()).toBe('1 of 3');
  });

  it('opens on the first card not answered yet', async () => {
    await show({ checks: [{ lat: 13.6, lon: 44.0, clue: 't', verdict: 'yes' }] });
    expect(progress()).toBe('2 of 3');
    expect(cards()[0].classList.contains('yes')).toBe(true);
  });

  it('keeps its cards while the result behind it is scored again', async () => {
    await show();
    props.spots = [{ ...SPOTS[1], lat: 20 }];
    flushSync();
    await settle();
    expect(load).toHaveBeenCalledTimes(1);
    expect(cards()).toHaveLength(3);
  });

  it('confirms what the map found too, and asks nothing when no place faces a way', async () => {
    const found = SPOTS.map((spot) => ({ ...spot, clues: CLUES.map((clue) => ({ id: clue.id, state: 'found' })) }));
    await show({ spots: found });
    expect(load.mock.calls[0][0].spots.map((one) => one.ids)).toEqual([['r', 't', 'b'], ['r', 't', 'b']]);
    unmount(app);
    document.body.innerHTML = '';
    await show({ spots: SPOTS.map((spot) => ({ ...spot, heading: null })) });
    expect(load).not.toHaveBeenCalled();
    expect(text()).toContain('Nothing to look at closer: no place here faces a way.');
  });

  it('says what it left out and what is past the cap', async () => {
    await show({}, { ...ANSWER, left_out: [{ spot: 1, clue: 'r', why: 'Too much ground to read in one look.' }], more: 4 });
    expect(text()).toContain('4 more past these 3');
    expect(text()).toContain('1 clue with no ground to look at.');
  });

  it('says when the route fails', async () => {
    await show({ load: async () => Promise.reject(new Error('The app could not say where to look.')) });
    expect(document.querySelector('[role="alert"]').textContent).toContain('could not say where to look');
  });

  it('numbers a place as Results does when it is opened on one', async () => {
    await show({ spots: [SPOTS[1]], result: { spots: SPOTS } }, { cards: [card(0, 't', 13.6, 44.02)], left_out: [], more: 0 });
    expect(cards()[0].querySelector('.cc-rank').textContent).toBe('2');
    expect(text()).toContain('Spot 2, facing 90° E');
  });

  it('goes back to the map', async () => {
    await show();
    button('Back to the map').click();
    expect(onclose).toHaveBeenCalled();
  });
});

// -- from above -------------------------------------------------------------------------------

/** A frame 400 by 300 looking straight down from about 90 m, half a metre a pixel, its top facing `turn`. */
function aboveSpot(lat, lon, turn, extra = {}) {
  const t = (turn * Math.PI) / 180;
  const a = [200 * Math.cos(t), -200 * Math.sin(t)];
  const b = [-150 * Math.sin(t), -150 * Math.cos(t)];
  const ground = [
    [a[0], b[0], -0.5 * a[0] - 0.5 * b[0]],
    [a[1], b[1], -0.5 * a[1] - 0.5 * b[1]],
    [0, 0, 1],
  ];
  const uv = [
    [0, 0],
    [1, 0],
    [1, 1],
    [0, 1],
  ];
  const spot = { lat, lon, turn, height_m: 92, found: 4, against: 0, unknown: 1, of: 5, ground, frame_uv: uv, frame_centre: [lat, lon], ...extra };
  spot.frame = uv.map((p) => layAt(spot, p)).map(({ lat: a1, lon: b1 }) => [a1, b1]);
  return spot;
}
const ABOVE = [aboveSpot(13.6, 44.0, 30), aboveSpot(13.62, 44.02, 200)];
const PICTURE = { path: 'media/drone.jpg', url: null, kind: 'image', at: 0, title: 'drone' };

describe('Look closer from above', () => {
  let restore = [];

  /** A browser that loads pictures and draws on canvases, as far as the sheet needs one. */
  function paintable() {
    const Before = globalThis.Image;
    class Loaded {
      constructor() {
        this.naturalWidth = 400;
        this.naturalHeight = 300;
        this.onload = null;
      }
      set src(value) {
        this._src = value;
        queueMicrotask(() => this.onload?.());
      }
      get src() {
        return this._src;
      }
    }
    globalThis.Image = Loaded;
    const proto = globalThis.HTMLCanvasElement.prototype;
    const getContext = proto.getContext;
    const toDataURL = proto.toDataURL;
    proto.getContext = () => new Proxy({}, { get: () => () => {} });
    proto.toDataURL = () => 'data:image/png;base64,FRAME';
    restore.push(() => {
      globalThis.Image = Before;
      proto.getContext = getContext;
      proto.toDataURL = toDataURL;
    });
  }

  afterEach(() => {
    for (const undo of restore) undo();
    restore = [];
  });

  async function showAbove(extra = {}) {
    const verify = extra.verify ?? vi.fn(async () => ({ fits: true, inliers: 142, matches: 150, share: 0.95, moved_m: 17.2, ground: ABOVE[0].ground, frame: ABOVE[0].frame.map(([a, b]) => [a + 0.0001, b]) }));
    await show({ mode: 'above', spots: ABOVE, clues: [], frameUrl: 'blob:frame', picture: PICTURE, caseId: 'case-1', ...extra, verify });
    return verify;
  }

  it('lays a card per place without asking the clues route, and asks after the whole frame', async () => {
    await showAbove();
    expect(load).not.toHaveBeenCalled();
    expect(cards()).toHaveLength(2);
    expect(progress()).toBe('1 of 2');
    expect(text()).toContain('Does the frame fit the imagery here?');
    expect(text()).toContain('Spot 1 · top faces 30° NE · about 90 m up · 4 of 5 found');
    expect(text()).toContain('Spot 2, top faces 200° S');
    const laid = surfaces[0].set.mock.calls.at(-1)[0];
    expect(laid.map((shape) => shape.id)).toEqual(['casing', 'outline', 'spot']);
    expect(laid.find((shape) => shape.id === 'outline').points[0]).toEqual({ lat: ABOVE[0].frame[0][0], lon: ABOVE[0].frame[0][1] });
  });

  it('lays what was traced over the imagery, each line in its state there, and takes it off with D', async () => {
    const line = (id, points) => ({ id, kind: 'road', shape: { kind: 'line', points } });
    const TRACED = [line('a', [[0.5, 0.5], [0.5, 0]]), line('b', [[0, 0.5], [1, 0.5]])];
    const spot = { ...ABOVE[0], elements: [{ id: 'a', state: 'found' }, { id: 'b', state: 'unknown' }] };
    await showAbove({ spots: [spot], clues: TRACED });
    const ids = () => surfaces[0].set.mock.calls.at(-1)[0].map((shape) => shape.id);
    expect(ids()).toEqual(['casing', 'outline', 'l-case-a', 'l-a', 'l-case-b', 'l-b', 'spot']);
    const [a, b] = ['l-a', 'l-b'].map((id) => surfaces[0].set.mock.calls.at(-1)[0].find((shape) => shape.id === id));
    // traced from the middle of the frame up, so it runs from the place to its top edge
    expect(a.points[0]).toEqual(expect.objectContaining({ lat: expect.closeTo(13.6, 6), lon: expect.closeTo(44.0, 6) }));
    expect(a.points[1].lat).toBeGreaterThan(13.6);
    expect(a.style.dash).toBeUndefined();
    expect(b.style.dash).toEqual([5, 4]);
    expect(button('Drawing').getAttribute('aria-pressed')).toBe('true');
    press('d');
    expect(ids()).toEqual(['casing', 'outline', 'spot']);
    expect(button('Drawing').getAttribute('aria-pressed')).toBe('false');
    button('Drawing').click();
    flushSync();
    expect(ids()).toContain('l-a');
    // the map keeps where the analyst moved it: the drawing alone changes
    expect(stubMap.engine.fitBounds).toHaveBeenCalledTimes(1);
  });

  it('answers the whole frame with one check at the place', async () => {
    await showAbove();
    press('y');
    expect(setCheck).toHaveBeenCalledWith(ABOVE[0], FRAME_CHECK, 'yes');
    expect(cards()[0].classList.contains('yes')).toBe(true);
    press('n');
    expect(setCheck).toHaveBeenLastCalledWith(ABOVE[1], FRAME_CHECK, 'no');
    expect(text()).toContain('All looked at.');
  });

  it('opens on the first place not answered yet', async () => {
    await showAbove({ checks: [{ lat: 13.6, lon: 44.0, clue: FRAME_CHECK, verdict: 'no' }] });
    expect(progress()).toBe('2 of 2');
    expect(cards()[0].classList.contains('no')).toBe(true);
  });

  it('lays the frame on the map, see-through as the slider says, and blinks it with B', async () => {
    paintable();
    await showAbove();
    await settle();
    const map = stubMap.engine.impl;
    expect(map.addSource).toHaveBeenCalledWith('landmarks-frame', expect.objectContaining({ type: 'image', url: 'data:image/png;base64,FRAME' }));
    const slider = document.querySelector('.lc-opacity input');
    slider.value = '40';
    slider.dispatchEvent(new Event('input', { bubbles: true }));
    flushSync();
    expect(map.setPaintProperty).toHaveBeenLastCalledWith('landmarks-frame', 'raster-opacity', 0.4);
    // a key pressed on the slider is the sheet's still
    slider.dispatchEvent(new KeyboardEvent('keydown', { key: 'b', bubbles: true, cancelable: true }));
    flushSync();
    expect(map.setLayoutProperty).toHaveBeenLastCalledWith('landmarks-frame', 'visibility', 'none');
    expect(button('Blink').getAttribute('aria-pressed')).toBe('true');
    press('B');
    expect(map.setLayoutProperty).toHaveBeenLastCalledWith('landmarks-frame', 'visibility', 'visible');
    expect(cards()[0].querySelector('canvas.cc-frame')).not.toBeNull();
    expect(setCheck).not.toHaveBeenCalled();
  });

  it('matches the frame against the imagery on a press, and says it on the card and the map', async () => {
    const verify = await showAbove();
    button('Match the imagery').click();
    await settle();
    expect(verify).toHaveBeenCalledWith({
      case: 'case-1',
      picture: 'media/drone.jpg',
      spot: { lat: 13.6, lon: 44.0, ground: ABOVE[0].ground, frame_uv: ABOVE[0].frame_uv },
    });
    expect(text()).toContain('Fits the imagery: 142 matching points, 17 m off.');
    expect(cards()[0].querySelector('.cc-note').textContent).toBe('Fits · 142');
    expect(surfaces[0].set.mock.calls.at(-1)[0].map((shape) => shape.id)).toContain('fitted');
    press('ArrowRight');
    expect(text()).not.toContain('Fits the imagery');
  });

  it('says a frame that does not fit, and a match that failed', async () => {
    await showAbove({ verify: vi.fn(async () => ({ fits: false, inliers: 6, matches: 40, share: 0.15, moved_m: null, ground: null, frame: null })) });
    button('Match the imagery').click();
    await settle();
    expect(text()).toContain("Doesn't fit the imagery (6 matching points).");
    expect(cards()[0].querySelector('.cc-note').textContent).toBe('No fit');
    app && unmount(app);
    app = null;
    document.body.innerHTML = '';
    await showAbove({ verify: vi.fn(async () => Promise.reject(new Error('The imagery could not be read here.'))) });
    button('Match the imagery').click();
    await settle();
    expect(text()).toContain('The imagery could not be read here.');
  });

  it('matches only a picture the case keeps', async () => {
    await showAbove({ picture: { path: null, url: 'blob:x', kind: 'image' } });
    expect(button('Match the imagery').disabled).toBe(true);
  });

  it('says when no place lays the frame', async () => {
    await showAbove({ spots: [{ lat: 1, lon: 1 }] });
    expect(text()).toContain('no place here lays the frame on the ground');
  });
});

describe('look closer at a pattern’s places', () => {
  const PLACES = [
    {
      lat: 16.18,
      lon: 44.78,
      matched: 1,
      against: 0,
      of: 2,
      within_m: 500,
      clues: [
        { id: 'p1', state: 'found', at: [16.181, 44.781] },
        { id: 'p2', state: 'unknown' },
      ],
    },
  ];
  const ITEMS = [
    { id: 'p1', kind: 'worship' },
    { id: 'p2', kind: 'tower' },
  ];

  it('lays a card for each thing without asking the route: one not found in a disk round the place first, one found in a box where the map has it', async () => {
    await show({ mode: 'pattern', spots: PLACES, clues: ITEMS });
    expect(load).not.toHaveBeenCalled();
    expect(cards()).toHaveLength(2);
    expect(text()).toContain('Do you see the tower in the outline?');
    const outline = surfaces[0].set.mock.calls.at(-1)[0].find((shape) => shape.id === 'outline');
    // a disk of the pattern's radius round the place
    expect(outline.points).toHaveLength(36);
    press('y');
    expect(setCheck).toHaveBeenCalledWith(PLACES[0], 'p2', 'yes');
    const box = surfaces[0].set.mock.calls.at(-1)[0].find((shape) => shape.id === 'outline');
    expect(box.points).toHaveLength(4);
  });
});

