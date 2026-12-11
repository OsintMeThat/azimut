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
// what draws the case's layers and saved work needs a real map
vi.mock('../satellite/AddedLayersOverlay.svelte', () => import('./Overlay.stub.svelte'));
vi.mock('../satellite/LayerGeometry.svelte', () => import('./Overlay.stub.svelte'));
vi.mock('../satellite/SavedOverlay.svelte', () => import('./Overlay.stub.svelte'));
vi.mock('../satellite/PersonalLayerPanel.svelte', () => import('./Overlay.stub.svelte'));

const PROVIDERS = [
  { id: 'esri-world-imagery', label: 'Esri World Imagery', imagery: true, max_zoom: 19, tile_size: 256, oversample: 1 },
  { id: 'opentopomap', label: 'OpenTopoMap', imagery: false, max_zoom: 17, tile_size: 256, oversample: 1 },
  { id: 'mapbox-satellite', label: 'Mapbox Satellite', imagery: true, max_zoom: 22, tile_size: 256, oversample: 1, needs_key: true },
];
/** The roads seen from space in the area loaded as `p1`. */
const SEEN = {
  type: 'FeatureCollection',
  features: [{ type: 'Feature', geometry: { type: 'LineString', coordinates: [[6, 45], [6.01, 45.01]] }, properties: { origin: 'both' } }],
  count: 1,
  truncated: false,
  credits: ['Road detections © Microsoft (ODbL)'],
};
const ANSWERS = { '/api/satellite/providers': PROVIDERS, '/api/settings': { usage: {}, month: '2026-12' }, '/api/landmarks/seen/p1': SEEN };
vi.mock('../../lib/api.js', () => ({
  api: {
    get: vi.fn(async (path) => ANSWERS[path] ?? {}),
    post: vi.fn(async () => ({})),
    put: vi.fn(async () => ({})),
    patch: vi.fn(),
    del: vi.fn(),
  },
}));

/** Every surface made, in the order made: what the map data holds of a kind, the thin tiles, the area, the ghost, the plan, the corners, the spots, the labels, the ghost's names. */
const surfaces = [];
vi.mock('../../lib/map/surface.js', () => ({
  createSurface: vi.fn(() => {
    const surface = { set: vi.fn(), patch: vi.fn(), clear: vi.fn(), destroy: vi.fn() };
    surfaces.push(surface);
    return surface;
  }),
}));
const [FEATURES, TILES, OUTLINE, GHOST, PLAN, CORNERS, SPOTS, LABELS, TAGS] = [0, 1, 2, 3, 4, 5, 6, 7, 8];
/** What a surface holds now: its last `set`. */
const held = (index) => surfaces[index].set.mock.calls.at(-1)?.[0] ?? [];
const ids = (index) => held(index).map((shape) => shape.id);

vi.mock('../../lib/landmarks/heat.js', async (original) => {
  const real = await original();
  return { ...real, heatUrl: () => 'data:image/png;base64,HEAT', heatPixels: vi.fn(real.heatPixels) };
});

const { stubMap } = await import('./MapSurface.stub.svelte');
const { liveProps } = await import('./MapProps.fixture.svelte.js');
const { prefs, uiState } = await import('../../lib/state.svelte.js');
const { api } = await import('../../lib/api.js');
const { default: LandmarksMap } = await import('./LandmarksMap.svelte');
const { STATE_COLOURS } = await import('../../lib/landmarks/laid.js');
const { heatPixels, LOOKS } = await import('../../lib/landmarks/heat.js');

/** Where the fake map looks: (45, 6) at z14 unless a test builds it elsewhere; a jump moves it. */
let cameraAt = { lat: 45, lon: 6, zoom: 14, bearing: 0 };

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
    camera: () => ({ ...cameraAt }),
    getZoom: () => 14,
    setView: vi.fn(),
    setCamera: vi.fn((next) => (cameraAt = { lat: next.lat, lon: next.lon, zoom: next.zoom, bearing: next.bearing ?? 0 })),
    maxZoom: () => 19,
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
  uiState.mapView = null;
  uiState.mapPoint = null;
  cameraAt = { lat: 45, lon: 6, zoom: 14, bearing: 0 };
  prefs.mapSync = true;
  localStorage.clear();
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

  it('lands once on the case’s last area while no other map tab has looked anywhere, never on the world', () => {
    const props = showLive({ area: [] });
    expect(engine.fitBounds).not.toHaveBeenCalled();
    // the case's last area, read a moment later
    props.lastArea = AREA;
    flushSync();
    expect(engine.fitBounds).toHaveBeenCalledTimes(1);
    const [box] = engine.fitBounds.mock.calls[0];
    expect([box.south, box.north].map((v) => Math.round(v * 100) / 100)).toEqual([44.99, 45.01]);
    props.lastArea = AREA.map((p) => ({ lat: p.lat + 1, lon: p.lon }));
    flushSync();
    expect(engine.fitBounds).toHaveBeenCalledTimes(1);
  });

  it('opens where the other map tabs look, turned as they are, the case’s last area giving way to it', () => {
    uiState.mapView = { lat: 45, lon: 6, zoom: 12, bearing: 30, by: 'satellite' };
    // the map is built on the view it is handed
    cameraAt = { lat: 45, lon: 6, zoom: 12, bearing: 30 };
    const props = showLive({ area: [] });
    const stub = document.querySelector('.stub');
    expect(JSON.parse(stub.dataset.view)).toEqual({ lat: 45, lon: 6, zoom: 12 });
    expect(stub.dataset.bearing).toBe('30');
    props.lastArea = AREA;
    flushSync();
    expect(engine.fitBounds).not.toHaveBeenCalled();
    expect(engine.setCamera).not.toHaveBeenCalled();
  });

  it('never lands elsewhere once the analyst has moved the map by hand', () => {
    const props = showLive({ area: [] });
    document.querySelector('.lm').dispatchEvent(new PointerEvent('pointerdown', { bubbles: true }));
    props.lastArea = AREA;
    flushSync();
    expect(engine.fitBounds).not.toHaveBeenCalled();
  });

  it('goes to the area on a press, wherever the map was left', () => {
    show({ area: AREA });
    engine.fitBounds.mockClear();
    document.querySelector('button[aria-label="Go to the area"]').click();
    flushSync();
    expect(engine.fitBounds).toHaveBeenCalledTimes(1);
    const [box] = engine.fitBounds.mock.calls[0];
    expect([box.south, box.north, box.west, box.east].map((v) => Math.round(v * 100) / 100)).toEqual([44.99, 45.01, 5.99, 6.01]);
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

describe('one camera with the other map tabs', () => {
  const THERE = { lat: 13.1, lon: 43.8, zoom: 12, bearing: 30, by: 'satellite' };
  const away = (tool) => {
    uiState.tool = tool;
    flushSync();
  };

  it('writes where it comes to rest, for the other tabs and for Coords & Sky', () => {
    show({ area: AREA });
    stubMap.settle({ lat: 45.01, lon: 6.02, zoom: 15, bearing: 10 });
    expect(uiState.mapView).toEqual({ lat: 45.01, lon: 6.02, zoom: 15, bearing: 10, by: 'landmarks' });
    expect(uiState.mapPoint).toEqual({ lat: 45.01, lon: 6.02, zoom: 15 });
  });

  it('takes where another tab left the window once it shows, in one move, and never moves while hidden', () => {
    show({ area: AREA });
    away('satellite');
    uiState.mapView = THERE;
    flushSync();
    expect(engine.setCamera).not.toHaveBeenCalled();
    away('landmarks');
    expect(engine.setCamera).toHaveBeenCalledTimes(1);
    expect(engine.setCamera).toHaveBeenCalledWith(THERE);
    // back again with nothing moved since: it is already there
    away('satellite');
    away('landmarks');
    expect(engine.setCamera).toHaveBeenCalledTimes(1);
  });

  it('follows the chain moving the window while it shows', () => {
    show({ area: AREA });
    uiState.mapView = { ...THERE, by: 'link' };
    flushSync();
    expect(engine.setCamera).toHaveBeenCalledWith({ ...THERE, by: 'link' });
  });

  it('keeps its own camera with the switch off in Settings', () => {
    prefs.mapSync = false;
    show({ area: AREA });
    away('satellite');
    uiState.mapView = THERE;
    away('landmarks');
    expect(engine.setCamera).not.toHaveBeenCalled();
  });

  it('goes to a search opened while another tab shows once it shows, rather than where that tab looks', () => {
    const props = showLive({ area: AREA });
    engine.fitBounds.mockClear();
    away('satellite');
    uiState.mapView = THERE;
    props.area = AREA.map((p) => ({ lat: p.lat + 1, lon: p.lon + 2 }));
    flushSync();
    // a hidden map has no size to frame in
    expect(engine.fitBounds).not.toHaveBeenCalled();
    away('landmarks');
    expect(engine.fitBounds).toHaveBeenCalledTimes(1);
    expect(engine.setCamera).not.toHaveBeenCalled();
    // where it comes to rest there is where the other tabs go
    stubMap.settle({ lat: 46, lon: 8, zoom: 13, bearing: 0 });
    expect(uiState.mapView.by).toBe('landmarks');
  });
});

describe('the base map and the layers', () => {
  /** The providers read, as the corner reads them once mounted. */
  async function showRead(props) {
    show(props);
    await vi.waitFor(() => expect(document.querySelector('.chip .name')?.textContent).toBe('Esri World Imagery'));
  }
  const headings = () => [...document.querySelectorAll('.sub-head')].map((entry) => entry.textContent.replace(/\s+/g, ' ').trim());

  it('offers every imagery provider the other map tabs do, one needing a key listed and locked', async () => {
    await showRead({ area: AREA });
    document.querySelector('.chip[aria-label="Imagery provider"]').click();
    flushSync();
    const options = [...document.querySelectorAll('[role="option"]')];
    expect(options.map((option) => option.querySelector('.name').textContent)).toEqual(['Esri World Imagery', 'OpenTopoMap', 'Mapbox Satellite']);
    expect(options[2].disabled).toBe(true);
    expect(options[2].textContent).toContain('Needs a key');
    options[1].click();
    flushSync();
    expect(document.querySelector('.stub').dataset.provider).toBe('opentopomap');
  });

  it('lists every layer the other map tabs offer under the same headings, and draws what is switched on', async () => {
    await showRead({ area: AREA });
    const trigger = document.querySelector('.layer-menu > button');
    // borders on in a case that never said otherwise
    expect(trigger.textContent.replace(/\s+/g, ' ').trim()).toBe('Layers 1');
    trigger.click();
    flushSync();
    expect(headings()).toEqual(['Reference 1', 'Events 0', 'Case 0', 'My layers 0', 'Added layers 0']);
    const eye = (label) => document.querySelector(`button.eye[aria-label="${label}"]`);
    // a layer that needs a key stays listed, locked, with the way to get one
    expect(eye('Active fires').disabled).toBe(true);
    expect(JSON.parse(document.querySelector('.stub').dataset.overlays)).toEqual(['boundaries']);
    eye('Roads').click();
    flushSync();
    expect(JSON.parse(document.querySelector('.stub').dataset.overlays)).toEqual(['boundaries', 'roads']);
    expect([...document.querySelectorAll('button')].some((one) => one.textContent.trim() === 'New layer')).toBe(true);
  });

  it('closes the menu on Escape before anything else the key does', async () => {
    await showRead({ area: [] });
    stubMap.click({ lat: 45, lon: 6 });
    document.querySelector('.layer-menu > button').click();
    flushSync();
    press('Escape');
    expect(document.querySelector('.layer-menu .menu')).toBeNull();
    // the corner put down is still there
    expect(held(CORNERS)).toHaveLength(1);
  });

  it('leaves the map’s clicks to the area while it is drawn: the case’s layers go inert', () => {
    show({ area: [] });
    expect([...document.querySelectorAll('.overlay-stub')].map((one) => one.dataset.interactive)).toContain('false');
    unmount(live);
    live = null;
    document.body.innerHTML = '';
    show({ area: AREA });
    expect([...document.querySelectorAll('.overlay-stub')].map((one) => one.dataset.interactive)).not.toContain('false');
  });
});

describe('the map data on show', () => {
  it('names a clue’s eye on a line of its own, and folds the Map data layers into one line of who drew them and what is cut', () => {
    const done = (over) => ({ status: 'done', features: [], inView: null, truncated: false, note: '', ...over });
    show({
      area: AREA,
      features: [
        { key: 'kind:road', kind: 'road', ids: ['c1'], data: done({ total: 3, source: 'OpenStreetMap tiles' }) },
        { key: 'kind:buildings', kind: 'buildings', ids: [], data: done({ total: 900, inView: 30, truncated: true, source: 'Overture, OpenStreetMap tiles' }) },
        { key: 'kind:trees', kind: 'trees', ids: [], data: done({ total: 12, source: 'OpenStreetMap and ESA WorldCover, as the engine’s cells' }) },
      ],
    });
    expect(text()).toContain('Roads · 3 in the area · OpenStreetMap tiles');
    expect(text()).toContain('Layers · OpenStreetMap, Overture, ESA WorldCover · zoom in to see all the buildings');
    expect(text()).not.toContain('Buildings · 900 in the area');
  });
});

describe('the roads seen from space', () => {
  const asked = () => api.get.mock.calls.filter(([path]) => path.startsWith('/api/landmarks/seen/'));
  const eye = () => document.querySelector('button.eye[aria-label="Roads seen from space"]');
  const openMenu = () => {
    document.querySelector('.layer-menu > button').click();
    flushSync();
  };

  it('are read once the area’s data is in, never before, and drawn dashed under the eyes with their credits', async () => {
    const onseen = vi.fn((on) => (props.seenOn = on));
    const props = showLive({ area: AREA, prepared: { id: 'p1', state: 'running', tiles: 4 }, onseen });
    expect(asked()).toHaveLength(0);
    props.prepared = { id: 'p1', state: 'done', tiles: 4 };
    flushSync();
    await vi.waitFor(() => expect(ids(FEATURES)).toEqual(['seen-0']));
    expect(asked()).toHaveLength(1);
    expect(held(FEATURES)[0].style).toMatchObject({ dash: [4, 3], strokeWidth: 2.4 });
    expect(text()).toContain('Roads seen from space · 1 in the area · Road detections © Microsoft (ODbL)');
    // their row in the Layers menu, on while the area holds some, off on a press: the switch is the store's
    openMenu();
    expect(eye().getAttribute('aria-pressed')).toBe('true');
    eye().click();
    flushSync();
    expect(onseen).toHaveBeenLastCalledWith(false);
    expect(ids(FEATURES)).toEqual([]);
    expect(text()).not.toContain('Roads seen from space · 1 in the area');
  });

  it('tell the store where the map looks each time it settles, and, too many to draw at once, are read for that view', async () => {
    const VIEW = '44.97,5.96,45.03,6.04';
    api.get.mockImplementation(async (path) =>
      path === '/api/landmarks/seen/p1'
        ? { ...SEEN, count: 900, truncated: true }
        : path === `/api/landmarks/seen/p1?view=${VIEW}`
          ? { ...SEEN, count: 900, in_view: 1, truncated: false }
          : (ANSWERS[path] ?? {})
    );
    try {
      const onview = vi.fn();
      showLive({ area: AREA, prepared: { id: 'p1', state: 'done', tiles: 4 }, onview });
      await vi.waitFor(() => expect(onview).toHaveBeenCalledWith({ south: 44.97, north: 45.03, west: 5.96, east: 6.04 }));
      await vi.waitFor(() => expect(api.get).toHaveBeenCalledWith(`/api/landmarks/seen/p1?view=${VIEW}`));
      await vi.waitFor(() => expect(text()).toContain('Roads seen from space · 900 in the area · 1 in view'));
      const calls = onview.mock.calls.length;
      engine.handlers['view-settled']();
      expect(onview).toHaveBeenCalledTimes(calls + 1);
    } finally {
      api.get.mockImplementation(async (path) => ANSWERS[path] ?? {});
    }
  });

  it('stay listed and locked before an area’s data is in, and draw nothing of another loading', async () => {
    const props = showLive({ area: AREA });
    openMenu();
    expect(eye().disabled).toBe(true);
    props.prepared = { id: 'p1', state: 'done', tiles: 4 };
    flushSync();
    await vi.waitFor(() => expect(eye().disabled).toBe(false));
    // a new area loading: the old one's roads go
    props.prepared = { id: 'p2', state: 'running', tiles: 9 };
    flushSync();
    expect(ids(FEATURES)).toEqual([]);
    expect(eye().disabled).toBe(true);
  });

  it('stay drawn while more of the same area loads, read for the loading the search reads', async () => {
    const props = showLive({ area: AREA, prepared: { id: 'p1', state: 'done', tiles: 4 }, loadedId: 'p1' });
    await vi.waitFor(() => expect(ids(FEATURES)).toEqual(['seen-0']));
    props.prepared = { id: 'p2', state: 'running', tiles: 9 };
    flushSync();
    expect(ids(FEATURES)).toEqual(['seen-0']);
    expect(asked()).toHaveLength(1);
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

  it('draws the top tier alone, and the weaker ones once asked', () => {
    const props = showLive({ area: AREA, result: RESULT, clues: CLUES });
    expect(heatPixels.mock.calls.at(-1)[2]).toEqual({ top: true });
    props.weaker = true;
    flushSync();
    expect(heatPixels.mock.calls.at(-1)[2]).toEqual({ top: false });
  });

  it('draws a script’s results over the eyes’ layers, in the query’s style or Turbo’s own', () => {
    const point = { type: 'Feature', geometry: { type: 'Point', coordinates: [6.0, 45.0] }, properties: { type: 'node', id: 7, tags: { amenity: 'cafe' } } };
    const props = showLive({ area: AREA, result: RESULT, clues: CLUES });
    expect(held(FEATURES)).toEqual([]);
    props.script = { elements: { type: 'FeatureCollection', features: [point] }, style: [{ selector: 'node[amenity=cafe]', color: '#ff0000' }] };
    flushSync();
    expect(held(FEATURES)).toHaveLength(1);
    // the query's colour edges the point, as Turbo's MapCSS reads `color`
    expect(held(FEATURES)[0]).toMatchObject({ kind: 'dot', at: { lat: 45, lon: 6 }, style: { stroke: '#ff0000' } });
    props.script = null;
    flushSync();
    expect(held(FEATURES)).toEqual([]);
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

  it('names a pattern’s things in its places’ tips, with no plan to lay', () => {
    const pattern = { ...RESULT, spots: [], all_but_one: [{ lat: 44.995, lon: 6.0, missing: 'p2', within_m: 500 }] };
    show({ area: AREA, result: pattern, clues: [], names: [{ id: 'p1', kind: 'worship' }, { id: 'p2', kind: 'tower' }] });
    expect(held(SPOTS)[0].tip).toBe('Matches all but the tower');
    expect(button('Lay the plan')).toBeUndefined();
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

  it('thins a spot too close on screen to a better one to a dot, its number on hover', () => {
    const close = { ...RESULT, spots: [RESULT.spots[0], { ...RESULT.spots[1], lat: 45.005, lon: 5.9951 }] };
    show({ area: AREA, result: close, clues: CLUES });
    const spot = (id) => held(SPOTS).find((mark) => mark.id === id);
    expect(spot('spot-0').className).not.toContain('thin');
    expect(spot('spot-1').className).toContain('thin');
    expect(spot('spot-1').html).toContain('>2</span>');
  });

  it('shows the spot picked: its fan, a ray to each clue found, and the band of each it did not', () => {
    show({ area: AREA, result: RESULT, clues: CLUES, selected: 's:0' });
    expect(ids(GHOST)).toEqual(['fan', 'ahead', 'g-case-c1', 'g-c1', 'g-at-c1', 'g-case-c2', 'g-c2', 'g-case-c3', 'g-c3']);
    const ghost = (id) => held(GHOST).find((shape) => shape.id === id);
    // found: a ray to where the map has it; the others where they should stand, dashed
    expect(ghost('g-c1').points[1]).toEqual({ lat: 45.004, lon: 5.994 });
    expect(ghost('g-c1').style.stroke).toBe(STATE_COLOURS.found);
    expect(ghost('g-c2').style).toMatchObject({ stroke: STATE_COLOURS.unknown, dash: [5, 4] });
    expect(held(TAGS).map((tag) => tag.html)).toEqual([
      expect.stringMatching(/class="found".*✓.*road/),
      expect.stringMatching(/class="unknown".*\?.*tower/),
      expect.stringMatching(/class="unknown".*\?.*place of worship/),
    ]);
    expect(held(SPOTS).find((mark) => mark.id === 'spot-0').className).toContain('on');
    // a press on it again lets it go
    held(SPOTS).find((mark) => mark.id === 'spot-0').onClick();
    expect(onselect).toHaveBeenCalledWith(null);
  });

  it('shows where the clue a place one short misses should stand', () => {
    show({ area: AREA, result: RESULT, clues: CLUES, selected: 'n:0' });
    expect(ids(GHOST)).toEqual(['fan', 'ahead', 'g-case-c1', 'g-c1', 'g-case-c2', 'g-c2', 'g-case-c3', 'g-c3']);
    const missed = held(GHOST).find((shape) => shape.id === 'g-c3');
    expect(missed.style).toMatchObject({ stroke: STATE_COLOURS.unknown, dash: [5, 4] });
    expect(held(GHOST).find((shape) => shape.id === 'g-c1').style.stroke).toBe(STATE_COLOURS.found);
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

describe('the ghost', () => {
  it('lays the sketch at the best spot while none is picked, with no fan', () => {
    show({ area: AREA, result: RESULT, clues: CLUES });
    expect(ids(GHOST)).toEqual(['g-case-c1', 'g-c1', 'g-at-c1', 'g-case-c2', 'g-c2', 'g-case-c3', 'g-c3']);
    // from the best spot, facing its way
    expect(held(GHOST).find((shape) => shape.id === 'g-c1').points[0]).toEqual({ lat: 45.005, lon: 5.995 });
    expect(held(TAGS)).toHaveLength(3);
    expect(held(TAGS).every((tag) => tag.kind === 'marker' && tag.className === 'lm-ghost-tag')).toBe(true);
  });

  it('follows the selection', () => {
    const props = showLive({ area: AREA, result: RESULT, clues: CLUES });
    props.selected = 's:1';
    flushSync();
    // the second spot faces east, its clues said of none: each where it should stand
    const road = held(GHOST).find((shape) => shape.id === 'g-c1');
    expect(road.points[0].lat).toBeCloseTo(45, 4);
    expect(road.points[0].lon).toBeGreaterThan(6.005);
    expect(ids(GHOST).slice(0, 2)).toEqual(['fan', 'ahead']);
  });

  it('steps aside while the plan is laid by hand, and is put away and back with its button', () => {
    const props = showLive({ area: AREA, result: RESULT, clues: CLUES, laid: { lat: 45, lon: 6, heading: 0 } });
    expect(held(GHOST)).toEqual([]);
    expect(held(TAGS)).toEqual([]);
    expect(document.querySelector('button[aria-label="Sketch at the spot"]')).toBeNull();
    props.laid = null;
    flushSync();
    expect(held(GHOST).length).toBeGreaterThan(0);
    const toggle = document.querySelector('button[aria-label="Sketch at the spot"]');
    expect(toggle.getAttribute('aria-pressed')).toBe('true');
    toggle.click();
    flushSync();
    expect(held(GHOST)).toEqual([]);
    expect(toggle.getAttribute('aria-pressed')).toBe('false');
    toggle.click();
    flushSync();
    expect(held(GHOST).length).toBeGreaterThan(0);
  });

  it('draws nothing with no result', () => {
    show({ area: AREA, clues: CLUES });
    expect(held(GHOST)).toEqual([]);
    expect(document.querySelector('button[aria-label="Sketch at the spot"]')).toBeNull();
  });
});

describe('a result that says what the map holds against each place', () => {
  const DRAWN = [
    { id: 'c1', kind: 'road', how: 'photo', bearing: null, shape: { kind: 'line', points: [[-20, -150], [10, 300]] }, on_eye: true },
    { id: 'c2', kind: 'tower', how: 'click', bearing: 15, slack: 3, band: 'mid' },
    { id: 'c3', kind: 'worship', how: 'plan', bearing: null, shape: { kind: 'point', points: [[120, 600]] } },
  ];
  const V2 = {
    of: 3,
    heat: { ...RESULT.heat, against: b64([0, 1, 255, 2]) },
    levels: [
      { against: 0, matched: 3, places: 1 },
      { against: 1, matched: 2, places: 1 },
      { against: 2, matched: 1, places: 1 },
    ],
    spots: [
      {
        lat: 45.005,
        lon: 5.995,
        heading: 212,
        matched: 2,
        against: 1,
        of: 3,
        clues: [
          { id: 'c1', state: 'found', ok: true, at: [45.004, 5.994] },
          { id: 'c2', state: 'against', ok: false, why: 'A nearer tower stands in front of it on the map' },
          { id: 'c3', state: 'unknown', ok: false },
        ],
      },
      { lat: 45.0, lon: 6.005, heading: 90, matched: 3, against: 0, of: 3, clues: [] },
    ],
    all_but_one: [{ lat: 44.995, lon: 6.0, heading: 30, missing: 'c3', state: 'against' }],
  };

  it('reads the cell under the pointer with what is against it', () => {
    show({ area: AREA, result: V2, clues: DRAWN });
    engine.handlers['pointer-move']({ lat: 45.009, lon: 5.991 });
    flushSync();
    expect(text()).toContain('Nothing against · 3 of 3 found here · facing 212° SW');
    engine.handlers['pointer-move']({ lat: 45.009, lon: 6.009 });
    flushSync();
    expect(text()).toContain('1 against · 2 of 3 found here');
  });

  it('marks each spot in its tier and says what is against it, and the places one against by their clue', () => {
    show({ area: AREA, result: V2, clues: DRAWN });
    const marks = held(SPOTS);
    expect(marks.map((mark) => mark.id)).toEqual(['near-0', 'spot-0', 'spot-1']);
    expect(marks[1].tip).toBe('Against: the tower · 2 of 3 found · facing 212° SW: a click shows why');
    expect(marks[1].html).toContain(`--level:${LOOKS[3].colour}`);
    expect(marks[2].tip).toBe('Nothing against · 3 of 3 found · facing 90° E: a click shows why');
    expect(marks[2].html).toContain(`--level:${LOOKS[0].colour}`);
    expect(marks[0].tip).toBe('Only the place of worship against');
    expect(marks[0].html).toContain(`--level:${LOOKS[3].colour}`);
  });

  it('lays a drawn sketch at a spot in its states: a line through the eye, a point, a click', () => {
    show({ area: AREA, result: V2, clues: DRAWN, selected: 's:0' });
    const ghost = (id) => held(GHOST).find((shape) => shape.id === id);
    expect(ghost('g-c1').style.stroke).toBe(STATE_COLOURS.found);
    expect(ghost('g-c1').points).toHaveLength(2);
    // drawn from behind the eye to ahead of it: the spot lies between its ends
    const [from, to] = ghost('g-c1').points;
    expect(Math.sign(from.lat - 45.005)).not.toBe(Math.sign(to.lat - 45.005));
    expect(ghost('g-c2').style.stroke).toBe(STATE_COLOURS.against);
    expect(ghost('g-c3')).toMatchObject({ kind: 'dot', style: { fill: STATE_COLOURS.unknown } });
    expect(held(TAGS).map((tag) => tag.html)).toEqual([
      expect.stringContaining('road'),
      expect.stringMatching(/class="against".*✗.*tower/),
      expect.stringContaining('place of worship'),
    ]);
  });

  it('shows the clue a place one short misses against it there, the others found', () => {
    show({ area: AREA, result: V2, clues: DRAWN, selected: 'n:0' });
    const ghost = (id) => held(GHOST).find((shape) => shape.id === id);
    expect(ghost('g-c3').style.fill).toBe(STATE_COLOURS.against);
    expect(ghost('g-c1').style.stroke).toBe(STATE_COLOURS.found);
  });

  it('lays a drawn clue by hand where it is drawn, with no wedge', () => {
    show({ area: AREA, clues: DRAWN, laid: { lat: 45, lon: 6, heading: 0 } });
    expect(ids(PLAN)).toEqual(['plan-fan', 'shape-case-c1', 'shape-c1', 'wedge-c2', 'ray-case-c2', 'ray-c2', 'dot-c3']);
    expect(held(LABELS)).toHaveLength(3);
  });
});

describe('a search from above', () => {
  const ELEMENTS = [
    { id: 'e1', kind: 'road', shape: { kind: 'line', points: [[0.1, 0.5], [0.9, 0.5]] } },
    { id: 'e2', kind: 'buildings', shape: { kind: 'polygon', points: [[0.6, 0.2], [0.7, 0.2], [0.7, 0.3], [0.6, 0.3]] } },
  ];
  /** Straight down at one metre a pixel on a 1000 × 750 frame: (u, v) lies (u - 0.5) × 1000 m east and (0.5 - v) × 750 m north. */
  const GROUND = [[1000, 0, -500], [0, -750, 375], [0, 0, 1]];
  const spot = (extra) => ({
    lat: 45.005,
    lon: 5.995,
    turn: 212,
    metres_per_px: 1.4,
    height_m: 183,
    found: 1,
    against: 1,
    unknown: 0,
    of: 2,
    elements: [
      { id: 'e1', kind: 'road', state: 'found', off_m: 2.6 },
      { id: 'e2', kind: 'buildings', state: 'against', covered: 0.1 },
    ],
    frame: [
      [45.0084, 5.9886],
      [45.0084, 6.0014],
      [45.0016, 6.0014],
      [45.0016, 5.9886],
    ],
    frame_centre: [45.005, 5.995],
    camera_at: [44.999, 5.995],
    ground: GROUND,
    ...extra,
  });
  const ABOVE = {
    view: 'oblique',
    of: 2,
    scales: [1.2, 1.8],
    heat: { bounds: [44.99, 5.99, 45.01, 6.01], width: 2, height: 2, score: b64([254, 200, 255, 100]), turn: b64([106, 0, 255, 45]), scale: b64([1, 0, 255, 0]) },
    levels: [],
    spots: [spot(), spot({ lat: 45.0, lon: 6.005, turn: 90, found: 2, against: 0, elements: [{ id: 'e1', kind: 'road', state: 'found', off_m: 1 }, { id: 'e2', kind: 'buildings', state: 'found', covered: 0.9 }] })],
    dropped: [],
    unloaded: [],
  };

  it('lays its heat of fit, and reads the place under the pointer with its turn and scale', () => {
    show({ area: AREA, result: ABOVE, clues: ELEMENTS });
    expect(engine.impl.sources['landmarks-heat']).toMatchObject({ type: 'image', url: 'data:image/png;base64,HEAT' });
    engine.handlers['pointer-move']({ lat: 45.009, lon: 5.991 });
    flushSync();
    expect(text()).toContain('Fits about as well as the best · top faces 212° SW · 1.8 m/px');
    engine.handlers['pointer-move']({ lat: 44.991, lon: 6.009 });
    flushSync();
    expect(text()).toContain('Fits far behind the best · top faces 90° E · 1.2 m/px');
  });

  it('brings the frame laid at a spot picked close, with as much again round it', () => {
    show({ area: AREA, result: ABOVE, clues: ELEMENTS, selected: 's:1' });
    const call = engine.fitBounds.mock.calls.find(([, options]) => options?.maxZoom === 19);
    expect(call).toBeTruthy();
    // the frame runs 45.0016–45.0084 by 5.9886–6.0014: half its size again on each side
    expect(call[0].south).toBeCloseTo(44.9982, 4);
    expect(call[0].north).toBeCloseTo(45.0118, 4);
    expect(call[0].west).toBeCloseTo(5.9822, 4);
    expect(call[0].east).toBeCloseTo(6.0078, 4);
    expect(engine.setView).not.toHaveBeenCalled();
  });

  it('marks the spots in their tiers, each with its turn', () => {
    show({ area: AREA, result: ABOVE, clues: ELEMENTS });
    const marks = held(SPOTS);
    expect(marks.map((mark) => mark.id)).toEqual(['spot-0', 'spot-1']);
    expect(marks[0].tip).toBe('Against: the building · 1 of 2 found · top faces 212° SW: a click shows why');
    expect(marks[0].html).toContain(`--level:${LOOKS[3].colour}`);
    expect(marks[1].html).toContain(`--level:${LOOKS[0].colour}`);
  });

  it('lays the traced layout, the frame and the camera at the best spot, then at the one picked', () => {
    const props = showLive({ area: AREA, result: ABOVE, clues: ELEMENTS });
    expect(ids(GHOST)).toEqual(['frame', 'frame-top', 'sight', 'camera', 'l-case-e1', 'l-e1', 'l-case-e2', 'l-e2']);
    const road = held(GHOST).find((shape) => shape.id === 'l-e1');
    expect(road.style.stroke).toBe('#f4f1ea');
    // the road runs through the spot's centre, east and west of it
    expect(road.points[0].lon).toBeLessThan(5.995);
    expect(road.points[1].lon).toBeGreaterThan(5.995);
    expect(held(GHOST).find((shape) => shape.id === 'l-case-e2').style.stroke).toBe(STATE_COLOURS.against);
    expect(held(TAGS).map((tag) => tag.html)).toEqual([
      expect.stringMatching(/class="found".*✓.*road/),
      expect.stringMatching(/class="against".*✗.*building/),
      expect.stringContaining('camera'),
    ]);
    props.selected = 's:1';
    flushSync();
    const moved = held(GHOST).find((shape) => shape.id === 'l-e1');
    expect(moved.points[0].lat).toBeCloseTo(45.0, 6);
    // no fan: a frame from above faces no way of its own
    expect(ids(GHOST)).not.toContain('fan');
  });

  it('draws the map’s own roads under the frame at the spot picked, and the junctions found or missing there', async () => {
    ANSWERS['/api/landmarks/features/p1?kind=road'] = {
      type: 'FeatureCollection',
      count: 2,
      features: [
        { type: 'Feature', geometry: { type: 'LineString', coordinates: [[5.98, 45.005], [5.995, 45.005], [6.01, 45.005]] }, properties: { source: 'OpenStreetMap' } },
        { type: 'Feature', geometry: { type: 'LineString', coordinates: [[6.3, 45.3], [6.31, 45.31]] }, properties: { source: 'OpenStreetMap' } },
      ],
    };
    const junctioned = {
      ...ABOVE,
      junctions: [{ id: 'e1+e3', kind: 'T', at: [0.5, 0.5], elements: ['e1', 'e3'] }],
      spots: [spot({ junctions: { found: 0, of: 1, each: [{ id: 'e1+e3', state: 'missing' }] } }), ABOVE.spots[1]],
    };
    const props = showLive({ area: AREA, result: junctioned, clues: ELEMENTS, loadedId: 'p1' });
    // the best spot drawn with its junction; no roads before a spot is picked
    expect(ids(GHOST)).toContain('junction-e1+e3');
    expect(ids(GHOST).some((id) => id.startsWith('near-road'))).toBe(false);
    props.selected = 's:0';
    flushSync();
    await new Promise((resolve) => setTimeout(resolve, 0));
    flushSync();
    expect(api.get).toHaveBeenCalledWith('/api/landmarks/features/p1?kind=road');
    const near = held(GHOST).filter((shape) => shape.id.startsWith('near-road'));
    // the road across the frame, cut to it; the far one left out; under the frame and the layout
    expect(near).toHaveLength(1);
    expect(ids(GHOST).indexOf(near[0].id)).toBeLessThan(ids(GHOST).indexOf('frame'));
    expect(held(GHOST).find((shape) => shape.id === 'junction-e1+e3').style.stroke).toBe(STATE_COLOURS.against);
    props.selected = null;
    flushSync();
    expect(ids(GHOST).some((id) => id.startsWith('near-road'))).toBe(false);
    expect(text()).not.toContain('some may be missing');
    delete ANSWERS['/api/landmarks/features/p1?kind=road'];
  });

  it('says when the area held more roads than were read for the spot picked', async () => {
    ANSWERS['/api/landmarks/features/p1?kind=road'] = {
      type: 'FeatureCollection',
      count: 40000,
      truncated: true,
      features: [{ type: 'Feature', geometry: { type: 'LineString', coordinates: [[5.98, 45.005], [6.01, 45.005]] }, properties: {} }],
    };
    const props = showLive({ area: AREA, result: ABOVE, clues: ELEMENTS, loadedId: 'p1' });
    props.selected = 's:0';
    flushSync();
    await vi.waitFor(() => expect(text()).toContain('The map’s roads round the spot: the area holds more than are read, so some may be missing'));
    delete ANSWERS['/api/landmarks/features/p1?kind=road'];
  });

  it('draws no camera for a frame straight down', () => {
    show({ area: AREA, result: { ...ABOVE, view: 'nadir' }, clues: ELEMENTS });
    expect(ids(GHOST)).not.toContain('camera');
    expect(ids(GHOST)).toContain('frame');
  });

  it('has no plan to lay by hand, and puts its layout away with its button', () => {
    show({ area: AREA, result: ABOVE, clues: ELEMENTS, laid: { lat: 45, lon: 6, heading: 0 } });
    expect(button('Lay the plan')).toBeUndefined();
    expect(button('Take the plan off')).toBeUndefined();
    expect(held(PLAN)).toEqual([]);
    expect(document.querySelector('.lm-knob')).toBeNull();
    const toggle = document.querySelector('button[aria-label="Layout at the spot"]');
    toggle.click();
    flushSync();
    expect(held(GHOST)).toEqual([]);
    expect(held(TAGS)).toEqual([]);
  });

  it('reads the frame where the heat is clicked, and lays it there once read, a spot picked after letting it go', () => {
    const props = showLive({ area: AREA, result: ABOVE, clues: ELEMENTS });
    engine.handlers['pointer-move']({ lat: 45.009, lon: 5.991 });
    flushSync();
    expect(text()).toContain('Fits about as well as the best · top faces 212° SW · 1.8 m/px · click to lay the layout here');
    expect(document.querySelector('.lm.reads')).not.toBeNull();
    stubMap.click({ lat: 45.009, lon: 5.991 });
    expect(onselect).toHaveBeenCalledWith('h:45.0090000,5.9910000');
    // picked at once by the store: nothing laid while it is read, and said so
    props.selected = 'h:45.0090000,5.9910000';
    flushSync();
    expect(held(GHOST)).toEqual([]);
    expect(text()).toContain('Reading where you clicked…');
    // its answer stands as the spot picked: the layout and the frame laid there, brought close
    engine.fitBounds.mockClear();
    props.result = { ...ABOVE, here: spot({ lat: 45.008, lon: 5.992, here: { lat: 45.009, lon: 5.991 } }) };
    flushSync();
    expect(text()).not.toContain('Reading where you clicked');
    expect(ids(GHOST)).toEqual(expect.arrayContaining(['frame', 'l-e1', 'l-e2']));
    expect(held(GHOST).find((shape) => shape.id === 'l-e1').points[0].lat).toBeCloseTo(45.008, 6);
    expect(engine.fitBounds.mock.calls.some(([, options]) => options?.maxZoom === 19)).toBe(true);
    // no listed spot is lit for it
    expect(held(SPOTS).some((mark) => mark.className.includes(' on'))).toBe(false);
    // a spot picked from the list replaces it
    props.result = ABOVE;
    props.selected = 's:1';
    flushSync();
    expect(held(GHOST).find((shape) => shape.id === 'l-e1').points[0].lat).toBeCloseTo(45.0, 6);
  });

  it('says why a click could not be read', () => {
    show({ area: AREA, result: { ...ABOVE, here_error: 'The place clicked lies outside the area searched.' }, clues: ELEMENTS, selected: 'h:45.0090000,5.9910000' });
    expect(text()).toContain('Could not read there: The place clicked lies outside the area searched.');
  });

  it('reads nothing off the heat outside the area, with the heat put aside, or while the area is drawn again', () => {
    show({ area: AREA, result: ABOVE, clues: ELEMENTS });
    stubMap.click({ lat: 44.991, lon: 5.991 });
    stubMap.click({ lat: 46, lon: 7 });
    expect(onselect).not.toHaveBeenCalled();
    document.querySelector('button[aria-label="Heat"]').click();
    flushSync();
    stubMap.click({ lat: 45.009, lon: 5.991 });
    expect(onselect).not.toHaveBeenCalled();
    document.querySelector('button[aria-label="Heat"]').click();
    flushSync();
    document.querySelector('button[title="Draw the area again"]').click();
    flushSync();
    stubMap.click({ lat: 45.009, lon: 5.991 });
    expect(onselect).not.toHaveBeenCalled();
    // a result from the ground has no heat to read so
    unmount(live);
    live = null;
    show({ area: AREA, result: RESULT, clues: CLUES });
    stubMap.click({ lat: 45.009, lon: 5.991 });
    expect(onselect).not.toHaveBeenCalled();
  });

  it('offers no plan before a result when the search is from above', () => {
    show({ area: AREA, clues: ELEMENTS, above: true });
    expect(button('Lay the plan')).toBeUndefined();
  });
});
