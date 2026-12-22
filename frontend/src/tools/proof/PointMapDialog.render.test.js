// @vitest-environment happy-dom
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { flushSync, mount, unmount } from 'svelte';

/**
 * Moving a proof's point on the ground rather than in digits.
 *
 * The map itself is drawn by the engine and cannot be asserted here, so what is
 * pinned is the contract around it: where it opens, that the pin follows a
 * click, what the dialog hands back, and that it writes nothing — a coordinate
 * row is the only thing this dialog is allowed to change.
 */

const PROVIDERS = [
  {
    id: 'esri-world-imagery',
    label: 'Esri World Imagery',
    imagery: true,
    max_zoom: 19,
    tile_size: 256,
    oversample: 1,
  },
];

const get = vi.fn(async (path) => {
  if (path === '/api/satellite/providers') return PROVIDERS;
  if (path === '/api/settings') return { usage: {}, month: '2026-09' };
  if (path.includes('/imagery-date')) return { supported: false };
  return {};
});
const post = vi.fn(async () => ({}));
const put = vi.fn(async () => ({}));
vi.mock('../../lib/api.js', () => ({ api: { get, post, put, patch: vi.fn(), del: vi.fn() } }));

vi.mock('../../lib/state.svelte.js', () => ({
  prefs: { coordFormat: 'dd', units: 'metric', homeView: { lat: 43, lon: 25, zoom: 3 } },
  uiState: { tool: 'proof' },
}));

const engines = [];
function fakeEngine(opening, container) {
  const handlers = {};
  const engine = {
    handlers,
    impl: { on: vi.fn(), off: vi.fn() },
    container,
    camera: vi.fn(() => ({ ...opening, bearing: 0 })),
    getZoom: vi.fn(() => opening.zoom),
    setBearing: vi.fn(),
    resize: vi.fn(),
    on: vi.fn((name, handler) => {
      handlers[name] = handler;
      return () => delete handlers[name];
    }),
    destroy: vi.fn(),
  };
  engines.push(engine);
  return engine;
}
vi.mock('../../lib/map/engine.js', () => ({
  createMapEngine: vi.fn(async (element, { view }) => fakeEngine(view, element)),
}));

const setOverlay = vi.fn();
vi.mock('../../lib/map/basemap.js', () => ({
  OVERLAY_IDS: ['roads', 'boundaries', 'placenames', 'railway', 'power', 'seamarks', 'gpstraces'],
  createBasemaps: vi.fn(() => ({
    show: vi.fn(),
    setOverlay,
    setZoomCeiling: vi.fn(),
    dispose: vi.fn(),
  })),
}));

const set = vi.fn();
const patch = vi.fn();
const destroy = vi.fn();
vi.mock('../../lib/map/surface.js', () => ({
  createSurface: vi.fn(() => ({ set, patch, destroy })),
}));

const { default: PointMapDialog } = await import('./PointMapDialog.svelte');

const VIEW = { lat: 48.8584, lon: 2.2945, zoom: 17 };

let live;
const onpick = vi.fn();
const onclose = vi.fn();

async function settle() {
  for (let index = 0; index < 40; index += 1) await Promise.resolve();
  flushSync();
}

async function open(view = VIEW, extra = {}) {
  const target = document.createElement('div');
  document.body.append(target);
  live = mount(PointMapDialog, { target, props: { view, onpick, onclose, ...extra } });
  flushSync();
  await settle();
}

const button = (label) =>
  [...document.querySelectorAll('button')].find((entry) => entry.textContent.trim() === label);

beforeEach(() => {
  vi.clearAllMocks();
  engines.length = 0;
});

afterEach(() => {
  if (live) unmount(live);
  live = null;
  document.body.innerHTML = '';
});

describe('the leads of the scene the proof takes up', () => {
  const LEADS = [{ id: 'ld_1', n: 1, lat: 48.86, lon: 2.3 }, { id: 'ld_2', n: 3, lat: 48.87, lon: 2.31 }];

  it('draws and lists them, a press on either putting the point on it', async () => {
    await open(VIEW, { leads: LEADS, leadColor: '#40c4ff' });
    const [[shapes]] = set.mock.calls;
    expect(shapes.map((shape) => shape.id)).toEqual(['lead-ld_1', 'lead-ld_2', 'point']);
    expect(shapes[1].html).toContain('>3</text>');
    expect(shapes[1].html).toContain('#40c4ff');
    expect(document.querySelector('.leads h4').textContent).toBe('Leads');
    // from the list
    [...document.querySelectorAll('.leads button')][1].click();
    flushSync();
    expect(patch).toHaveBeenLastCalledWith('point', { at: { lat: 48.87, lon: 2.31 } });
    // and from its mark on the map
    shapes[0].onClick();
    flushSync();
    expect(patch).toHaveBeenLastCalledWith('point', { at: { lat: 48.86, lon: 2.3 } });
    button('Use this point').click();
    expect(onpick).toHaveBeenCalledWith({ lat: 48.86, lon: 2.3 });
  });

  it('measures the map again when its frame changes width, as the list comes or goes', async () => {
    const watched = [];
    const native = globalThis.ResizeObserver;
    globalThis.ResizeObserver = class {
      constructor(callback) { this.callback = callback; watched.push(this); }
      observe() {}
      disconnect() {}
    };
    try {
      await open(VIEW, { leads: LEADS });
      const engine = engines.at(-1);
      engine.resize.mockClear();
      // the dialog's own watch is the last made: the map's credits keep one of their own
      watched.at(-1).callback([]);
      expect(engine.resize).toHaveBeenCalled();
    } finally {
      globalThis.ResizeObserver = native;
    }
  });

  it('shows no list when the scene has none', async () => {
    await open();
    expect(document.querySelector('.leads')).toBeNull();
  });

  describe('a lead imported from another analyst', () => {
    const THEIRS = [
      { event: 'e1', graphic: 'unknown', pictures: [{ at: 0, path: '.inspect/clip.osa/1.png', credit: '© Them' }] },
      { event: 'e2', graphic: 'yes', pictures: [{ at: 0, path: '.inspect/clip.osa/2.png' }, { at: 1, path: '.inspect/clip.osa/2b.png' }] },
    ];
    const IMPORTED = [
      { id: 'ld_1', n: 1, lat: 48.86, lon: 2.3, role: 'location', theirs: true, osa: { event: 'e1', key: 'location' } },
      { id: 'ld_2', n: 2, lat: 48.87, lon: 2.31 },
      { id: 'ld_3', n: 3, lat: 48.88, lon: 2.32, role: 'camera', osa: { event: 'e2', key: 'camera#1' } },
    ];
    const shots = () => [...document.querySelectorAll('[data-testid="their-shot"]')];

    it('shows their proof picture beside it, full size on a press, and none beside the analyst\'s own', async () => {
      await open(VIEW, { leads: IMPORTED, theirs: THEIRS, caseId: 'c1' });
      const rows = [...document.querySelectorAll('.leads li')];
      expect(rows[0].querySelector('[data-testid="their-shot"] img').getAttribute('src')).toBe('/files/c1/.inspect/clip.osa/1.png');
      expect(rows[1].querySelector('[data-testid="their-shot"]')).toBeNull();
      shots()[0].click();
      flushSync();
      expect(document.querySelector('.viewer img').getAttribute('src')).toBe('/files/c1/.inspect/clip.osa/1.png');
      // the point stays where it was: the picture is looked at, not taken
      expect(onpick).not.toHaveBeenCalled();
      // the dialog under it stays open while the viewer closes
      window.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape' }));
      flushSync();
      expect(document.querySelector('.viewer')).toBeNull();
      expect(onclose).not.toHaveBeenCalled();
    });

    it('warns in place of a picture whose sources are said to be graphic, the press still opening it', async () => {
      await open(VIEW, { leads: IMPORTED, theirs: THEIRS, caseId: 'c1' });
      const graphic = shots()[1];
      expect(graphic.querySelector('img')).toBeNull();
      expect(graphic.title).toBe('Their sources show death, injury or remains');
      graphic.click();
      flushSync();
      expect(document.querySelector('.viewer img').getAttribute('src')).toBe('/files/c1/.inspect/clip.osa/2.png');
    });

    it('never walks onto a graphic picture with the arrows before its own press', async () => {
      await open(VIEW, { leads: IMPORTED, theirs: THEIRS, caseId: 'c1' });
      shots()[0].click();
      flushSync();
      window.dispatchEvent(new KeyboardEvent('keydown', { key: 'ArrowRight' }));
      flushSync();
      expect(document.querySelector('.viewer img').getAttribute('src')).toBe('/files/c1/.inspect/clip.osa/1.png');
      window.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape' }));
      flushSync();
      // once opened by its own press, the arrows reach it
      shots()[1].click();
      flushSync();
      window.dispatchEvent(new KeyboardEvent('keydown', { key: 'ArrowLeft' }));
      flushSync();
      expect(document.querySelector('.viewer img').getAttribute('src')).toBe('/files/c1/.inspect/clip.osa/1.png');
      // and every picture of that geolocation, not only the one beside the lead
      window.dispatchEvent(new KeyboardEvent('keydown', { key: 'ArrowLeft' }));
      flushSync();
      expect(document.querySelector('.viewer img').getAttribute('src')).toBe('/files/c1/.inspect/clip.osa/2b.png');
    });

    it('shows nothing more when the scene holds no imported geolocation', async () => {
      await open(VIEW, { leads: IMPORTED, caseId: 'c1' });
      expect(shots()).toHaveLength(0);
    });
  });
});

describe('moving a proof point on the map', () => {
  it('opens on the view it was handed, with the pin on it', async () => {
    await open();

    const [{ view }] = (await import('../../lib/map/engine.js')).createMapEngine.mock.calls.map(
      ([, options]) => options
    );
    expect(view).toMatchObject(VIEW);
    const [[shapes]] = set.mock.calls;
    expect(shapes).toHaveLength(1);
    expect(shapes[0]).toMatchObject({ kind: 'marker', at: { lat: 48.8584, lon: 2.2945 } });
    expect(shapes[0].draggable).toBe(true);
    expect(document.body.textContent).toContain('Click the map to move the pin.');
    expect(document.body.textContent).toContain('48.858400, 2.294500');
  });

  it('follows a click, without rebuilding the layer under the pin', async () => {
    await open();
    set.mockClear();

    engines[0].handlers.click({ lat: 48.873792, lon: 2.295028 });
    flushSync();

    expect(set).not.toHaveBeenCalled();
    expect(patch).toHaveBeenLastCalledWith('point', { at: { lat: 48.873792, lon: 2.295028 } });
    expect(document.body.textContent).toContain('48.873792, 2.295028');
  });

  it('hands the point back and closes, or closes with nothing said', async () => {
    await open();
    engines[0].handlers.click({ lat: 1.5, lon: -2.25 });
    flushSync();

    button('Use this point').click();
    expect(onpick).toHaveBeenCalledWith({ lat: 1.5, lon: -2.25 });
    expect(onclose).toHaveBeenCalled();

    onpick.mockClear();
    button('Cancel').click();
    expect(onpick).not.toHaveBeenCalled();
  });

  it('offers the reference layers, the borders already on', async () => {
    await open();

    expect(setOverlay).toHaveBeenCalledWith('boundaries', true, null);
    expect(setOverlay).toHaveBeenCalledWith('railway', false, undefined);
    expect(setOverlay).toHaveBeenCalledWith('placenames', false, undefined);

    button('Layers').click();
    flushSync();
    const names = [...document.querySelectorAll('.layers .name')].map((entry) =>
      entry.textContent.trim()
    );
    expect(names).toEqual([
      'Borders',
      'Place names',
      'Roads',
      'Railways',
      'Power lines',
      'Sea marks',
      'GPS traces',
    ]);

    setOverlay.mockClear();
    [...document.querySelectorAll('.layers button')]
      .find((entry) => entry.getAttribute('aria-label') === 'Railways')
      .click();
    await settle();
    expect(setOverlay).toHaveBeenCalledWith('railway', true, null);

    // the village names go on like any other layer
    [...document.querySelectorAll('.layers button')]
      .find((entry) => entry.getAttribute('aria-label') === 'Place names')
      .click();
    await settle();
    expect(setOverlay).toHaveBeenCalledWith('placenames', true, null);
  });

  it('checks a point before a save, handing it back without closing', async () => {
    const onlater = vi.fn();
    await open(VIEW, { check: { step: '1 of 2', label: 'Hangar' }, onlater });

    expect(document.body.textContent).toContain('Check point 1 of 2');
    expect(document.body.textContent).toContain('Hangar');
    expect(document.body.textContent).toContain('Taken from the imagery.');

    // kept where it is: the point is right as proposed
    button('Use this point').click();
    expect(onpick).toHaveBeenCalledWith({ lat: 48.8584, lon: 2.2945 });
    // the composer moves on to the next point, so the dialog does not close itself
    expect(onclose).not.toHaveBeenCalled();

    button('Later').click();
    expect(onlater).toHaveBeenCalled();
  });

  it('offers no Later before a post, which publishes the point', async () => {
    await open(VIEW, { check: { step: '', label: '' } });
    expect(document.body.textContent).toContain('Check the point');
    expect(button('Later')).toBeUndefined();
  });

  it('writes nothing: the dialog answers one question and files nothing', async () => {
    await open();
    engines[0].handlers.click({ lat: 1, lon: 2 });
    flushSync();
    button('Use this point').click();

    expect(post).not.toHaveBeenCalled();
    expect(put).not.toHaveBeenCalled();
  });
});
