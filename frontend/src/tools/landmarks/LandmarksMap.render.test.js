// @vitest-environment happy-dom
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { flushSync, mount, unmount } from 'svelte';

/**
 * Landmarks' map, as far as a page without WebGL can see it: what it lays on each of its surfaces,
 * the heat's picture handed to the map, the words over it, and what the area's corners and the
 * plan's handles send out. The map itself is the engine's, and is not asserted here.
 */

vi.mock('../satellite/MapSurface.svelte', () => import('./MapSurface.stub.svelte'));
vi.mock('../horizon/MapNavigation.svelte', () => import('../detect/MapSurface.stub.svelte'));

const PROVIDERS = [{ id: 'esri-world-imagery', label: 'Esri World Imagery', imagery: true, max_zoom: 19, tile_size: 256, oversample: 1 }];
vi.mock('../../lib/api.js', () => ({
  api: {
    get: vi.fn(async (path) => (path === '/api/satellite/providers' ? PROVIDERS : path === '/api/settings' ? { usage: {}, month: '2026-12' } : {})),
    post: vi.fn(async () => ({})),
    put: vi.fn(async () => ({})),
    patch: vi.fn(),
    del: vi.fn(),
  },
}));

/** Every surface made, in the order made: the thin tiles, the area, the picked place, the plan, the corners, the spots, the labels. */
const surfaces = [];
vi.mock('../../lib/map/surface.js', () => ({
  createSurface: vi.fn(() => {
    const surface = { set: vi.fn(), patch: vi.fn(), clear: vi.fn(), destroy: vi.fn() };
    surfaces.push(surface);
    return surface;
  }),
}));
const [TILES, OUTLINE, PICKED, PLAN, CORNERS, SPOTS, LABELS] = [0, 1, 2, 3, 4, 5, 6];
/** What a surface holds now: its last `set`. */
const held = (index) => surfaces[index].set.mock.calls.at(-1)?.[0] ?? [];
const ids = (index) => held(index).map((shape) => shape.id);

vi.mock('../../lib/landmarks/heat.js', async (original) => ({ ...(await original()), heatUrl: () => 'data:image/png;base64,HEAT' }));

const { stubMap } = await import('./MapSurface.stub.svelte');
const { liveProps } = await import('./MapProps.fixture.svelte.js');
const { uiState } = await import('../../lib/state.svelte.js');
const { default: LandmarksMap } = await import('./LandmarksMap.svelte');

/** A flat map 10,000 pixels a degree, (45, 6) in the middle of an 800 × 600 frame, north up. */
function fakeEngine() {
  const handlers = {};
  const sources = {};
  const order = [];
  const container = document.createElement('div');
  container.getBoundingClientRect = () => ({ left: 0, top: 0, width: 800, height: 600, right: 800, bottom: 600 });
  const impl = {
    sources,
    order,
    getStyle: () => ({ layers: order.map((id) => ({ id })) }),
    getLayer: (id) => (order.includes(id) ? { id } : undefined),
    getSource: (id) => sources[id],
    addSource: vi.fn((id, spec) => (sources[id] = { ...spec, updateImage: vi.fn() })),
    addLayer: vi.fn((spec) => order.push(spec.id)),
    removeLayer: vi.fn((id) => order.splice(order.indexOf(id), 1)),
    removeSource: vi.fn((id) => delete sources[id]),
    setLayoutProperty: vi.fn(),
  };
  return {
    handlers,
    impl,
    container,
    on: vi.fn((name, handler) => {
      handlers[name] = handler;
      return () => delete handlers[name];
    }),
    camera: () => ({ lat: 45, lon: 6, zoom: 14, bearing: 0 }),
    getZoom: () => 14,
    setView: vi.fn(),
    fitBounds: vi.fn(),
    fitPoints: vi.fn(),
    resize: vi.fn(),
    setBearing: vi.fn(),
    viewBounds: () => ({ south: 44.97, north: 45.03, west: 5.96, east: 6.04 }),
    latLngToContainerPoint: ({ lat, lon }) => ({ x: (lon - 6) * 10_000 + 400, y: (45 - lat) * 10_000 + 300 }),
    containerPointToLatLng: ({ x, y }) => ({ lat: 45 - (y - 300) / 10_000, lon: 6 + (x - 400) / 10_000 }),
  };
}

const AREA = [
  { lat: 44.99, lon: 5.99 },
  { lat: 44.99, lon: 6.01 },
  { lat: 45.01, lon: 6.01 },
  { lat: 45.01, lon: 5.99 },
];
const CLUES = [
  { id: 'c1', kind: 'road', bearing: -10, slack: 3, band: 'near', seen: true },
  { id: 'c2', kind: 'tower', bearing: 15, slack: 3, band: 'mid', seen: true },
  { id: 'c3', kind: 'worship', bearing: 25, slack: 3, band: 'mid', seen: true },
];
const b64 = (bytes) => btoa(String.fromCharCode(...bytes));
const RESULT = {
  of: 3,
  heat: { bounds: [44.99, 5.99, 45.01, 6.01], width: 2, height: 2, matched: b64([3, 2, 255, 1]), heading: b64([106, 255, 255, 0]) },
  levels: [{ matched: 3, places: 1 }, { matched: 2, places: 1 }],
  spots: [
    {
      lat: 45.005,
      lon: 5.995,
      heading: 212,
      matched: 2,
      of: 3,
      clues: [{ id: 'c1', ok: true, at: [45.004, 5.994], distance_m: 120, azimuth: 205, why: 'A road 120 m away at 205°' }],
      holds: [],
    },
    { lat: 45.0, lon: 6.005, heading: 90, matched: 3, of: 3, clues: [], holds: [] },
  ],
  all_but_one: [{ lat: 44.995, lon: 6.0, heading: 30, missing: 'c3' }],
};

let live = null;
let engine = null;
const onarea = vi.fn();
const onselect = vi.fn();
const onlaid = vi.fn();

/** The map mounted on `props` as they are: a reactive object stays one. */
function mountOn(props) {
  engine = fakeEngine();
  stubMap.engine = engine;
  const target = document.createElement('div');
  document.body.append(target);
  live = mount(LandmarksMap, { target, props });
  flushSync();
}

function show(props = {}) {
  mountOn({ onarea, onselect, onlaid, ...props });
}

/** The map mounted on props the test can change afterwards, as the store changes them. */
function showLive(props = {}) {
  const state = liveProps({ onarea, onselect, onlaid, ...props });
  mountOn(state);
  return state;
}

const button = (label) => [...document.querySelectorAll('button')].find((one) => one.textContent.trim() === label);
const text = () => document.body.textContent.replace(/\s+/g, ' ');
const press = (key) => {
  const event = new KeyboardEvent('keydown', { key, bubbles: true, cancelable: true });
  window.dispatchEvent(event);
  flushSync();
};
function pointer(type, target, x, y, extra = {}) {
  target.dispatchEvent(new PointerEvent(type, { bubbles: true, cancelable: true, button: 0, clientX: x, clientY: y, ...extra }));
  flushSync();
}

beforeEach(() => {
  vi.clearAllMocks();
  surfaces.length = 0;
  uiState.tool = 'landmarks';
});

afterEach(() => {
  onarea.mockReset();
  if (live) unmount(live);
  live = null;
  document.body.innerHTML = '';
});

describe('the area', () => {
  it('is drawn corner by corner, and closes with Done', () => {
    show({ area: [] });
    expect(text()).toContain('Click the map to put the area’s corners down');
    expect(document.querySelector('.stub').dataset.armed).toBe('grid-drawing');
    stubMap.click({ lat: 44.99, lon: 5.99 });
    stubMap.click({ lat: 44.99, lon: 6.01 });
    flushSync();
    expect(held(OUTLINE)[0]).toMatchObject({ id: 'area', kind: 'line' });
    stubMap.click({ lat: 45.01, lon: 6.01 });
    flushSync();
    // three corners: the first one closes it
    expect(held(CORNERS)).toHaveLength(3);
    expect(held(CORNERS)[0].html).toContain('closes');
    expect(text()).toContain('Close it on its first corner, or press Done');
    button('Done').click();
    flushSync();
    expect(onarea).toHaveBeenCalledWith([
      { lat: 44.99, lon: 5.99 },
      { lat: 44.99, lon: 6.01 },
      { lat: 45.01, lon: 6.01 },
    ]);
    expect(engine.fitBounds).toHaveBeenCalled();
  });

  it('closes on Enter and on its first corner, takes the last corner back on Backspace, and lets go on Escape', () => {
    show({ area: [] });
    for (const point of AREA) stubMap.click(point);
    flushSync();
    press('Backspace');
    expect(held(CORNERS)).toHaveLength(3);
    press('Enter');
    expect(onarea).toHaveBeenLastCalledWith(AREA.slice(0, 3));

    for (const point of AREA.slice(0, 3)) stubMap.click(point);
    flushSync();
    held(CORNERS)[0].onClick();
    flushSync();
    expect(onarea).toHaveBeenCalledTimes(2);

    stubMap.click(AREA[0]);
    flushSync();
    press('Escape');
    expect(held(CORNERS)).toHaveLength(0);
  });

  it('keys nothing while another tool is on screen', () => {
    show({ area: [] });
    for (const point of AREA.slice(0, 3)) stubMap.click(point);
    flushSync();
    uiState.tool = 'horizon';
    press('Enter');
    expect(onarea).not.toHaveBeenCalled();
  });

  it('once closed, moves a corner dragged when it is let go, and takes one away on a right-click', () => {
    show({ area: AREA });
    expect(held(OUTLINE)[0]).toMatchObject({ id: 'area', kind: 'polygon' });
    const corners = held(CORNERS);
    expect(corners.every((corner) => corner.draggable)).toBe(true);
    corners[1].onDrag({ lat: 44.98, lon: 6.02 });
    expect(surfaces[OUTLINE].patch).toHaveBeenCalledWith('area', { points: [AREA[0], { lat: 44.98, lon: 6.02 }, AREA[2], AREA[3]] });
    expect(onarea).not.toHaveBeenCalled();
    corners[1].onDragEnd();
    expect(onarea).toHaveBeenLastCalledWith([AREA[0], { lat: 44.98, lon: 6.02 }, AREA[2], AREA[3]]);
    corners[0].onContextMenu();
    expect(onarea).toHaveBeenLastCalledWith(AREA.slice(1));
  });

  it('is drawn again on Redraw, and kept on Cancel', () => {
    show({ area: AREA });
    button('Redraw').click();
    flushSync();
    expect(text()).toContain('Click the map to put the area’s corners down');
    button('Cancel').click();
    flushSync();
    expect(held(OUTLINE)[0].kind).toBe('polygon');
    expect(onarea).not.toHaveBeenCalled();
  });

  it('brings the map over an area that comes from elsewhere, once', () => {
    const props = showLive({ area: AREA });
    expect(engine.fitBounds).toHaveBeenCalledTimes(1);
    // a saved search opened, far from here
    const opened = AREA.map((p) => ({ lat: p.lat + 1, lon: p.lon + 2 }));
    props.area = opened;
    flushSync();
    expect(engine.fitBounds).toHaveBeenCalledTimes(2);
    const [box] = engine.fitBounds.mock.calls[1];
    expect([box.south, box.north, box.west, box.east].map((v) => Math.round(v * 100) / 100)).toEqual([45.99, 46.01, 7.99, 8.01]);
    // the same area handed again, as the store reads it back: nothing moves
    props.area = opened.map((p) => ({ ...p }));
    flushSync();
    expect(engine.fitBounds).toHaveBeenCalledTimes(2);
  });

  it('leaves the map where it is when the area changed is one edited here', () => {
    const props = showLive({ area: AREA });
    onarea.mockImplementation((points) => (props.area = points));
    const corners = held(CORNERS);
    corners[1].onDrag({ lat: 44.98, lon: 6.02 });
    corners[1].onDragEnd();
    flushSync();
    held(CORNERS)[0].onContextMenu();
    flushSync();
    expect(onarea).toHaveBeenCalledTimes(2);
    expect(engine.fitBounds).toHaveBeenCalledTimes(1);
  });

  it('leaves the map where it is for an area closed here, framed once as it closed', () => {
    const props = showLive({ area: [] });
    onarea.mockImplementation((points) => (props.area = points));
    for (const point of AREA.slice(0, 3)) stubMap.click(point);
    flushSync();
    button('Done').click();
    flushSync();
    expect(engine.fitBounds).toHaveBeenCalledTimes(1);
  });

  it('lets a redraw under way go for an area opened meanwhile', () => {
    const props = showLive({ area: AREA });
    button('Redraw').click();
    stubMap.click({ lat: 44.9, lon: 5.9 });
    flushSync();
    props.area = AREA.map((p) => ({ lat: p.lat + 1, lon: p.lon }));
    flushSync();
    expect(engine.fitBounds).toHaveBeenCalledTimes(2);
    expect(text()).not.toContain('Click the map to put the area’s corners down');
    expect(held(OUTLINE)[0]).toMatchObject({ kind: 'polygon', points: props.area.map((p) => ({ lat: p.lat, lon: p.lon })) });
  });

  it('moves nothing for an area taken away', () => {
    const props = showLive({ area: AREA });
    props.area = [];
    flushSync();
    expect(engine.fitBounds).toHaveBeenCalledTimes(1);
    expect(text()).toContain('Click the map to put the area’s corners down');
  });

  it('is dashed while its map data loads', () => {
    show({ area: AREA, prepared: { id: 'p1', state: 'running', tiles: 40, done: 12 } });
    expect(held(OUTLINE)[0].style.dash).toEqual([6, 4]);
    expect(text()).toContain('Loading the map data for this area');
  });
});

describe('the result', () => {
  it('lays the heat as a picture at its bounds, and reads the cell under the pointer', () => {
    show({ area: AREA, result: RESULT, clues: CLUES });
    const source = engine.impl.sources['landmarks-heat'];
    expect(source).toMatchObject({ type: 'image', url: 'data:image/png;base64,HEAT', coordinates: [[5.99, 45.01], [6.01, 45.01], [6.01, 44.99], [5.99, 44.99]] });
    engine.handlers['pointer-move']({ lat: 45.009, lon: 5.991 });
    flushSync();
    expect(text()).toContain('3 of 3 here · facing 212° SW');
    // outside the area, nothing
    engine.handlers['pointer-move']({ lat: 44.991, lon: 5.991 });
    flushSync();
    expect(text()).not.toContain('here ·');
  });

  it('puts the heat aside to read the imagery under it, and back', () => {
    show({ area: AREA, result: RESULT, clues: CLUES });
    const toggle = document.querySelector('button[aria-label="Heat"]');
    expect(toggle.getAttribute('aria-pressed')).toBe('true');
    toggle.click();
    flushSync();
    expect(engine.impl.setLayoutProperty).toHaveBeenLastCalledWith('landmarks-heat', 'visibility', 'none');
    engine.handlers['pointer-move']({ lat: 45.009, lon: 5.991 });
    flushSync();
    expect(text()).not.toContain('here ·');
    toggle.click();
    flushSync();
    expect(engine.impl.setLayoutProperty).toHaveBeenLastCalledWith('landmarks-heat', 'visibility', 'visible');
  });

  it('offers no heat switch before a result', () => {
    show({ area: AREA });
    expect(document.querySelector('button[aria-label="Heat"]')).toBeNull();
  });

  it('marks the spots in their level’s colour, and a click picks one', () => {
    show({ area: AREA, result: RESULT, clues: CLUES });
    const marks = held(SPOTS);
    expect(marks.map((mark) => mark.id)).toEqual(['near-0', 'spot-0', 'spot-1']);
    expect(marks[1].html).toContain('>1</span>');
    expect(marks[1].tip).toBe('2 of 3 · facing 212° SW: a click shows why');
    expect(marks[0].tip).toBe('Matches all but the place of worship');
    marks[2].onClick();
    expect(onselect).toHaveBeenCalledWith('s:1');
    marks[0].onClick();
    expect(onselect).toHaveBeenCalledWith('n:0');
  });

  it('shows the spot picked: its fan, a ray to each clue found, and the band of each it did not', () => {
    show({ area: AREA, result: RESULT, clues: CLUES, selected: 's:0' });
    expect(ids(PICKED)).toEqual(['fan', 'ahead', 'case-c1', 'ray-c1', 'at-c1', 'look-c2', 'look-c3']);
    expect(held(PICKED).find((shape) => shape.id === 'at-c1').tip).toBe('A road 120 m away at 205°');
    expect(held(SPOTS).find((mark) => mark.id === 'spot-0').className).toContain('on');
    // a press on it again lets it go
    held(SPOTS).find((mark) => mark.id === 'spot-0').onClick();
    expect(onselect).toHaveBeenCalledWith(null);
  });

  it('shows where the clue a place one short misses should stand', () => {
    show({ area: AREA, result: RESULT, clues: CLUES, selected: 'n:0' });
    expect(ids(PICKED)).toEqual(['fan', 'ahead', 'missing-c3']);
    expect(held(PICKED)[2].tip).toBe('The place of worship: check the imagery here');
  });

  it('brings a place picked off screen onto it', () => {
    show({ area: AREA, result: { ...RESULT, spots: [{ ...RESULT.spots[0], lat: 46, lon: 7 }] }, clues: CLUES, selected: 's:0' });
    expect(engine.setView).toHaveBeenCalledWith(expect.objectContaining({ lat: 46, lon: 7 }), 14);
  });
});

describe('the coverage', () => {
  it('tints the thin tiles only, says what each holds, and says what the tint means', () => {
    const coverage = {
      tiles: [
        { bounds: [44.99, 5.99, 45.0, 6.0], osm: 30, all: 200, share: 0.15, built_up: 0.3 },
        { bounds: [45.0, 5.99, 45.01, 6.0], osm: 190, all: 200, share: 0.95, built_up: 0.3 },
        { bounds: [45.0, 6.0, 45.01, 6.01], osm: 0, all: 0, share: null, built_up: 0 },
      ],
      says: ['OpenStreetMap has 15% of the buildings Overture holds here.'],
    };
    show({ area: AREA, coverage });
    const tiles = held(TILES);
    expect(tiles).toHaveLength(1);
    expect(tiles[0]).toMatchObject({ kind: 'rect', bounds: { south: 44.99, west: 5.99, north: 45.0, east: 6.0 }, tip: 'OpenStreetMap holds 15% of the 200 buildings known here' });
    expect(tiles[0].style.fillOpacity).toBe(0.3);
    expect(text()).toContain('Tinted where the map holds few of the buildings known');
  });

  it('draws nothing with no coverage', () => {
    show({ area: AREA, coverage: null });
    expect(held(TILES)).toEqual([]);
    expect(text()).not.toContain('Tinted where');
  });
});

describe('the plan laid by hand', () => {
  it('is laid in the middle of the map, ahead up the screen', () => {
    show({ area: AREA, clues: CLUES });
    button('Lay the plan').click();
    expect(onlaid).toHaveBeenCalledWith({ lat: 45, lon: 6, heading: 0 });
  });

  it('is offered only once there are clues', () => {
    show({ area: AREA, clues: [] });
    expect(button('Lay the plan')).toBeUndefined();
  });

  it('draws each clue from its point at its heading, named', () => {
    show({ area: AREA, clues: CLUES, laid: { lat: 45, lon: 6, heading: 90 } });
    expect(ids(PLAN)).toEqual(['plan-fan', 'wedge-c1', 'ray-case-c1', 'ray-c1', 'wedge-c2', 'ray-case-c2', 'ray-c2', 'wedge-c3', 'ray-case-c3', 'ray-c3']);
    expect(held(LABELS).map((label) => label.html)).toEqual([
      expect.stringContaining('>road</span>'),
      expect.stringContaining('>tower</span>'),
      expect.stringContaining('>place of worship</span>'),
    ]);
    // the road, 10° left of east, lies a little north of the line east
    const ray = held(PLAN).find((shape) => shape.id === 'ray-c1').points;
    expect(ray[1].lon).toBeGreaterThan(6);
    expect(ray[1].lat).toBeGreaterThan(45);
  });

  it('moves with its centre and goes out once let go, the labels moved rather than laid again', () => {
    show({ area: AREA, clues: CLUES, laid: { lat: 45, lon: 6, heading: 0 } });
    const centre = document.querySelector('.lm-centre');
    expect(centre.style.left).toBe('400px');
    const labelsSet = surfaces[LABELS].set.mock.calls.length;
    pointer('pointerdown', centre, 400, 300);
    pointer('pointermove', window, 500, 300);
    expect(onlaid).not.toHaveBeenCalled();
    expect(held(PLAN).find((shape) => shape.id === 'ray-c1').points[0].lon).toBeCloseTo(6.01, 6);
    expect(surfaces[LABELS].set.mock.calls.length).toBe(labelsSet);
    expect(surfaces[LABELS].patch).toHaveBeenCalled();
    pointer('pointerup', window, 500, 300);
    expect(onlaid).toHaveBeenCalledTimes(1);
    const [moved] = onlaid.mock.calls[0];
    expect(moved.lat).toBeCloseTo(45, 6);
    expect(moved.lon).toBeCloseTo(6.01, 6);
    expect(moved.heading).toBe(0);
  });

  it('turns with its knob, by steps of five degrees, and shows the way it faces meanwhile', () => {
    show({ area: AREA, clues: CLUES, laid: { lat: 45, lon: 6, heading: 0 } });
    const knob = document.querySelector('.lm-knob');
    // north up: the knob stands straight above the centre
    expect(knob.style.left).toBe('400px');
    expect(knob.style.top).toBe('254px');
    pointer('pointerdown', knob, 400, 254);
    // down and to the right of the centre: south-east
    pointer('pointermove', window, 452, 352);
    expect(text()).toContain('135° SE');
    pointer('pointerup', window, 452, 352);
    expect(onlaid).toHaveBeenCalledWith({ lat: 45, lon: 6, heading: 135 });
  });

  it('turns from the keyboard, and comes off the map', () => {
    show({ area: AREA, clues: CLUES, laid: { lat: 45, lon: 6, heading: 350 } });
    document.querySelector('.lm-knob').dispatchEvent(new KeyboardEvent('keydown', { key: 'ArrowRight', bubbles: true, cancelable: true }));
    expect(onlaid).toHaveBeenLastCalledWith({ lat: 45, lon: 6, heading: 355 });
    document.querySelector('.lm-knob').dispatchEvent(new KeyboardEvent('keydown', { key: 'ArrowRight', shiftKey: true, bubbles: true, cancelable: true }));
    expect(onlaid).toHaveBeenLastCalledWith({ lat: 45, lon: 6, heading: 5 });
    button('Take the plan off').click();
    expect(onlaid).toHaveBeenLastCalledWith(null);
  });

  it('works with no area and no data at all', () => {
    show({ area: [], clues: CLUES, laid: { lat: 45, lon: 6, heading: 30 } });
    expect(ids(PLAN)).toContain('wedge-c2');
    expect(document.querySelector('.lm-knob')).not.toBeNull();
    expect(engine.impl.sources['landmarks-heat']).toBeUndefined();
  });
});
