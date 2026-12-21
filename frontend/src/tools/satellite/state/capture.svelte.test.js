// @vitest-environment happy-dom
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { createCaptureState, LAST_WORD_MS, PRESETS, RATIOS } from './capture.svelte.js';
import { prefs } from '../../../lib/state.svelte.js';

/**
 * What a capture records, and what it refuses to record.
 *
 * The sizing arithmetic (lib/captureSize.js) and the crop registration
 * (lib/screenCrop.js) have their own tests. What is asserted here is the part
 * that makes a capture evidence: which provider the pixels are filed under,
 * which road they came down, and every case where the answer is "no" rather
 * than a picture that overstates itself.
 */

const TILES = { id: 'esri-world-imagery', label: 'Esri', max_zoom: 19 };
const WIDGET = { id: 'gmaps-satellite', label: 'Google', widget: true, capturable: false };
const VIEW_ONLY = { id: 'osm', label: 'OSM', capturable: false };

const HERE = { lat: 48.85, lon: 2.35, zoom: 16 };

let api;
let notify;
let reloadCase;
let engine;
let element;
let basemap;
let pin;
let pixels;
let rects;
let armedOff;
let extension;

// The marquee's drag, stood in for: a test draws the box it wants with `drawBox`.
let dragDone = null;
vi.mock('../../../lib/map/gestures.js', () => ({
  startRectDrag: (_facade, _event, { onDone }) => { dragDone = onDone; },
}));
/** Drag a box from (x0, y0) to (x1, y1) on the armed marquee. */
function drawBox(capture, x0, y0, x1, y1) {
  capture.startSelect({ button: 0 });
  dragDone?.({ x0, y0, x1, y1 });
}

vi.mock('../../../lib/extBridge.js', () => ({
  extensionVersion: () => extension,
  captureTab: () => Promise.reject(new Error('no extension here')),
}));

function store(overrides = {}) {
  return createCaptureState({
    api,
    notify,
    ensureCase: async () => ({ id: 'case-1' }),
    reloadCase,
    engine: () => engine,
    element: () => element,
    view: () => HERE,
    bearing: () => 30,
    marker: () => pin,
    basemap: () => basemap,
    maxZoom: () => basemap?.max_zoom ?? 19,
    provenance: () => pixels,
    onRect: (rect) => rects.push(rect),
    onArm: () => (armedOff += 1),
    // most cases here press the centred capture; the default is checked on its own
    startMode: 'center',
    ...overrides,
  });
}

beforeEach(() => {
  api = { post: vi.fn(async () => ({})), put: vi.fn(async () => ({})) };
  notify = vi.fn();
  reloadCase = vi.fn(async () => {});
  engine = {
    camera: () => HERE,
    latLngToContainerPoint: ({ lat, lon }) => ({ x: lon * 100, y: lat * 100 }),
    containerPointToLatLng: ({ x, y }) => ({ lat: y / 100, lon: x / 100 }),
  };
  element = { getBoundingClientRect: () => ({ x: 0, y: 0, width: 1600, height: 900 }) };
  basemap = TILES;
  pin = { style: 'crosshair', at: null };
  pixels = { provider: 'esri-world-imagery', imageryDate: '2024-05-01' };
  rects = [];
  armedOff = 0;
  extension = '1.0.0';
  // The marks tick lives in the app-wide preference rather than in the store,
  // so one test ticking it would otherwise arrive ticked in the next.
  prefs.captureScaleNorth = false;
  prefs.captureLayers = false;
});

describe('the output shape', () => {
  it('starts on a preset, and reads its size off the catalogue', () => {
    const capture = store();
    const chosen = PRESETS.find((entry) => entry.id === capture.preset);
    expect(capture.size).toEqual([chosen.w, chosen.h]);
  });

  it('clamps a custom size to what the backend will take', () => {
    const capture = store();
    capture.preset = 'custom';
    capture.customW = 99999;
    capture.customH = 4;
    const [w, h] = capture.size;
    expect(w).toBeLessThanOrEqual(4096);
    expect(h).toBeGreaterThanOrEqual(256);
  });

  it('drags free-form until a ratio is locked', () => {
    const capture = store();
    expect(capture.lock).toBe(null);
    capture.ratio = '16:9';
    expect(capture.lock).toBeCloseTo(16 / 9);
    expect(RATIOS.find((entry) => entry.id === '1:1').r).toBe(1);
  });
});

describe('which road the pixels come down', () => {
  it('stitches tiles for an ordinary basemap', async () => {
    const capture = store();
    capture.run();
    await vi.waitFor(() => expect(api.post).toHaveBeenCalled());
    expect(api.post.mock.calls[0][0]).toBe('/api/cases/case-1/satellite/capture');
  });

  it('refuses outright on a view-only basemap', () => {
    basemap = VIEW_ONLY;
    const capture = store();
    expect(capture.blocked).toBe(true);
    capture.run();
    expect(api.post).not.toHaveBeenCalled();
  });

  it('treats a widget basemap as capturable, just down the other road', () => {
    basemap = WIDGET;
    const capture = store();
    // capturable=false on the catalogue entry, but the button still works
    expect(capture.widget).toBe(true);
    expect(capture.blocked).toBe(false);
  });

  it('explains the missing extension before drawing any frame', () => {
    basemap = WIDGET;
    extension = null;
    const capture = store();
    capture.run();
    expect(capture.extGate).toBe(true);
    expect(api.post).not.toHaveBeenCalled();
  });

  it('never files a tile capture for a widget basemap', async () => {
    basemap = WIDGET;
    const capture = store();
    capture.run();
    await vi.waitFor(() => expect(notify).toHaveBeenCalled());
    // the grab fails in this harness; what matters is which route it took
    expect(api.post).not.toHaveBeenCalled();
  });
});

describe('what a capture records', () => {
  it('files the provider that drew the pixels, not the one that was chosen', async () => {
    // the analyst picked a billed basemap; eco swapped in free imagery
    basemap = { id: 'bing-aerial', label: 'Bing', max_zoom: 19 };
    pixels = { provider: 'esri-world-imagery', imageryDate: '2023-01-01' };
    const capture = store();
    capture.run();
    await vi.waitFor(() => expect(api.post).toHaveBeenCalled());
    expect(api.post.mock.calls[0][1].provider).toBe('esri-world-imagery');
  });

  it('carries the imagery acquisition date beside the capture date', async () => {
    const capture = store();
    capture.run();
    await vi.waitFor(() => expect(api.post).toHaveBeenCalled());
    expect(api.post.mock.calls[0][1].imagery_date).toBe('2024-05-01');
    expect(api.post.mock.calls[0][1].imagery_exact).toBe(true);
  });

  it('says when that date is only the provider estimate', async () => {
    pixels = { provider: 'esri-world-imagery', imageryDate: '2024-05-01', imageryExact: false };
    const capture = store();
    capture.run();
    await vi.waitFor(() => expect(api.post).toHaveBeenCalled());
    expect(api.post.mock.calls[0][1].imagery_exact).toBe(false);
  });

  it('records the frame centre when no pin was moved', async () => {
    const capture = store();
    capture.run();
    await vi.waitFor(() => expect(api.post).toHaveBeenCalled());
    const body = api.post.mock.calls[0][1];
    expect([body.marker_lat, body.marker_lon]).toEqual([HERE.lat, HERE.lon]);
    expect([body.marker_x, body.marker_y]).toEqual([0, 0]);
  });

  it('records the moved pin, and where it sits inside the crop', async () => {
    pin = { style: 'pin', at: { lat: 48.9, lon: 2.4 } };
    const capture = store();
    capture.run();
    await vi.waitFor(() => expect(api.post).toHaveBeenCalled());
    const body = api.post.mock.calls[0][1];
    expect(body.marker_lat).toBe(48.9);
    expect(body.marker_style).toBe('pin');
    // the pin is north-east of centre, so it is offset from it
    expect(body.marker_x).not.toBe(0);
  });

  it('keeps the bearing, so a turned map is filed turned', async () => {
    const capture = store();
    capture.run();
    await vi.waitFor(() => expect(api.post).toHaveBeenCalled());
    expect(api.post.mock.calls[0][1].bearing).toBe(30);
  });

  it('re-reads the case, so the panel shows what was just filed', async () => {
    const capture = store();
    capture.run();
    await vi.waitFor(() => expect(reloadCase).toHaveBeenCalled());
  });
});

describe('when a capture is imperfect', () => {
  it('says how many tiles were missing rather than filing quietly', async () => {
    api.post = vi.fn(async () => ({ tiles_missing: 3 }));
    const capture = store();
    capture.run();
    await vi.waitFor(() => expect(notify).toHaveBeenCalled());
    expect(notify.mock.calls[0][0]).toContain('3 missing tile');
    expect(notify.mock.calls[0][1]).toBe('warn');
  });

  it('says when tiles were upscaled, since that is in the provenance too', async () => {
    api.post = vi.fn(async () => ({ tiles_upscaled: 2 }));
    const capture = store();
    capture.run();
    await vi.waitFor(() => expect(notify).toHaveBeenCalled());
    expect(notify.mock.calls[0][0]).toContain('upscaled');
    expect(notify.mock.calls[0][1]).toBe('warn');
  });

  it('names the failure and files nothing', async () => {
    api.post = vi.fn(async () => {
      throw new Error('disk full');
    });
    const capture = store();
    capture.run();
    await vi.waitFor(() => expect(notify).toHaveBeenCalled());
    expect(notify.mock.calls[0][0]).toContain('disk full');
    expect(notify.mock.calls[0][1]).toBe('danger');
    expect(capture.busy).toBe(false);
  });

  it('takes one capture at a time, so a double press files one crop', async () => {
    let release;
    api.post = vi.fn(() => new Promise((resolve) => (release = () => resolve({}))));
    const capture = store();
    capture.run();
    await vi.waitFor(() => expect(capture.busy).toBe(true));
    capture.run();
    expect(api.post).toHaveBeenCalledTimes(1);
    release();
  });
});

describe('the area put in a note', () => {
  const ENTITY = { id: 'e_cap', type: 'capture', label: '48.850000, 2.350000', attrs: { path: 'media/sat.png' } };

  it('arms the marquee and files the box dragged through the tile road, asking for the same view to be reused', async () => {
    api.post = vi.fn(async () => ({ path: 'media/sat.png', entity: ENTITY }));
    const capture = store();
    const asked = capture.takeForNote();
    expect(capture.armed).toBe(true);
    expect(armedOff).toBe(1); // another map mode stood down for it
    expect(api.post).not.toHaveBeenCalled(); // nothing is taken before the box is drawn
    drawBox(capture, 100, 100, 500, 400);
    const answer = await asked;
    expect(api.post.mock.calls[0][0]).toBe('/api/cases/case-1/satellite/capture');
    expect(api.post.mock.calls[0][1]).toMatchObject({ reuse: true, imagery_date: '2024-05-01', provider: 'esri-world-imagery' });
    expect(answer).toEqual({ entity: ENTITY, fresh: true, width: 400, height: 300 });
    expect(capture.armed).toBe(false);
    expect(reloadCase).toHaveBeenCalled();
    // the note says it went in; the capture says nothing of its own
    expect(notify).not.toHaveBeenCalled();
  });

  it('cites a view already filed in that state without re-reading the case', async () => {
    api.post = vi.fn(async () => ({ path: 'media/sat.png', entity: ENTITY, reused: true }));
    const capture = store();
    const asked = capture.takeForNote();
    drawBox(capture, 0, 0, 300, 200);
    expect((await asked).fresh).toBe(false);
    expect(reloadCase).not.toHaveBeenCalled();
  });

  it('still says when tiles were missing, since that is in the picture', async () => {
    api.post = vi.fn(async () => ({ path: 'media/sat.png', entity: ENTITY, tiles_missing: 2 }));
    const capture = store();
    const asked = capture.takeForNote();
    drawBox(capture, 0, 0, 300, 200);
    await asked;
    expect(notify.mock.calls[0][0]).toContain('2 missing tile');
  });

  it('is called off without a word by Escape, another mode or Cancel, and files nothing', async () => {
    const capture = store();
    const escaped = capture.takeForNote();
    capture.disarm(); // Escape, or another map mode taking the left button
    await expect(escaped).rejects.toMatchObject({ name: 'AbortError' });
    const controller = new AbortController();
    const cancelled = capture.takeForNote({ signal: controller.signal });
    controller.abort();
    await expect(cancelled).rejects.toMatchObject({ name: 'AbortError' });
    expect(capture.armed).toBe(false);
    // a slipped click is no box: the wait goes on
    const waiting = capture.takeForNote();
    drawBox(capture, 10, 10, 12, 12);
    expect(capture.armed).toBe(true);
    capture.toggleSelect();
    await expect(waiting).rejects.toMatchObject({ name: 'AbortError' });
    expect(api.post).not.toHaveBeenCalled();
  });

  it('refuses with a sentence on a view-only basemap, and for Google without the extension', async () => {
    basemap = VIEW_ONLY;
    await expect(store().takeForNote()).rejects.toThrow('for viewing only');
    basemap = WIDGET;
    extension = null;
    const capture = store();
    await expect(capture.takeForNote()).rejects.toThrow('Azimut Capture extension');
    expect(capture.extGate).toBe(true);
    expect(capture.armed).toBe(false);
    expect(api.post).not.toHaveBeenCalled();
  });

  it('refuses while another capture runs, and is free again after a failure', async () => {
    let release;
    api.post = vi.fn(() => new Promise((resolve) => (release = () => resolve({ entity: ENTITY }))));
    const capture = store();
    const first = capture.takeForNote();
    drawBox(capture, 0, 0, 300, 200);
    await vi.waitFor(() => expect(capture.busy).toBe(true));
    await expect(capture.takeForNote()).rejects.toThrow('already running');
    release();
    await first;
    api.post = vi.fn(async () => {
      throw new Error('offline');
    });
    const failing = capture.takeForNote();
    drawBox(capture, 0, 0, 300, 200);
    await expect(failing).rejects.toThrow('offline');
    expect(capture.busy).toBe(false);
  });
});

describe('the marquee', () => {
  it('arming it turns off whatever else owns the left button', () => {
    const capture = store();
    expect(capture.toggleSelect()).toBe(true);
    expect(armedOff).toBe(1);
  });

  it('arming it shuts the settings popover, which would cover the map', () => {
    const capture = store();
    capture.menuOpen = true;
    capture.toggleSelect();
    expect(capture.menuOpen).toBe(false);
  });

  it('disarming clears the outline it left on the map', () => {
    const capture = store();
    capture.toggleSelect();
    capture.toggleSelect();
    expect(capture.armed).toBe(false);
    expect(rects.at(-1)).toBe(null);
  });

  it('stands down for another mode without claiming anything back', () => {
    const capture = store();
    capture.toggleSelect();
    armedOff = 0;
    capture.disarm();
    expect(capture.armed).toBe(false);
    expect(armedOff).toBe(0); // it is the arriving mode that says what it turns off
  });

  it('ignores a drag while it is not armed', () => {
    const capture = store();
    capture.startSelect({ button: 0 });
    expect(rects).toEqual([]);
  });

  it('ignores anything but the left button', () => {
    const capture = store();
    capture.toggleSelect();
    capture.startSelect({ button: 1 });
    expect(rects).toEqual([]);
  });

  it('starts the main button on Capture an area', () => {
    const capture = store({ startMode: undefined });
    expect(capture.mode).toBe('select');
    capture.mode = 'center';
    expect(capture.mode).toBe('center');
  });

  it('runs the marquee, not the centred frame, when that is the mode', () => {
    const capture = store();
    capture.mode = 'select';
    capture.run();
    expect(capture.armed).toBe(true);
    expect(api.post).not.toHaveBeenCalled(); // the box has still to be drawn
  });
});

describe('the paste fallback', () => {
  it('says why the screen grab is unavailable and leaves the paste path open', async () => {
    const capture = store();
    expect(await capture.grabView()).toBe(null);
    expect(notify).toHaveBeenCalledWith(
      expect.stringContaining('Paste a screenshot instead'),
      'warn',
      6000
    );
  });

  it('files a pasted image at the map view, marked as unframed', async () => {
    const capture = store();
    expect(await capture.fileBlob(new Blob(['x']))).toBe(true);
    const [path, form] = api.post.mock.calls[0];
    expect(path).toBe('/api/cases/case-1/satellite/screenshot');
    expect(form.get('framed')).toBe('false');
    expect(form.get('lat')).toBe(String(HERE.lat));
  });

  it('reports a filing failure rather than pretending it landed', async () => {
    api.post = vi.fn(async () => {
      throw new Error('refused');
    });
    const capture = store();
    expect(await capture.fileBlob(new Blob(['x']))).toBe(false);
    expect(notify).toHaveBeenCalledWith(expect.stringContaining('refused'), 'danger', 6000);
  });
});

describe('the scale bar and north arrow tick', () => {
  /**
   * The one option in this menu that outlives the session. It is not held here:
   * `prefs` is, so a second map tab shows the same tick and a reload keeps it.
   */
  it('starts off, and says so on the capture it takes', async () => {
    const capture = store();
    expect(capture.scaleNorth).toBe(false);
    capture.run();
    await vi.waitFor(() => expect(api.post).toHaveBeenCalled());
    expect(api.post.mock.calls[0][1].scale_north).toBe(false);
  });

  it('is remembered in settings the moment it is ticked', async () => {
    const capture = store();
    capture.scaleNorth = true;
    await vi.waitFor(() => expect(api.put).toHaveBeenCalled());
    expect(api.put.mock.calls[0]).toEqual([
      '/api/settings/prefs',
      { capture_scale_north: true },
    ]);
    expect(capture.scaleNorth).toBe(true);
  });

  it('rides on a tile capture and on a screen crop alike', async () => {
    const capture = store();
    capture.scaleNorth = true;
    capture.run();
    await vi.waitFor(() => expect(api.post).toHaveBeenCalled());
    expect(api.post.mock.calls[0][1].scale_north).toBe(true);
  });

  it('stays ticked for this session when settings refuse to keep it', async () => {
    api.put = vi.fn(async () => {
      throw new Error('no');
    });
    const capture = store();
    capture.scaleNorth = true;
    await vi.waitFor(() => expect(notify).toHaveBeenCalled());
    expect(notify.mock.calls[0][1]).toBe('warn');
    expect(capture.scaleNorth).toBe(true);
  });
});

describe('a view tilted over the relief', () => {
  function fakeCanvas() {
    const drawn = [];
    return {
      width: 0,
      height: 0,
      drawn,
      getContext: () => ({ drawImage: (...args) => drawn.push(args) }),
      toBlob: (done) => done(new Blob(['png'])),
    };
  }

  function drawing(complete = true) {
    const made = fakeCanvas();
    const real = document.createElement.bind(document);
    vi.spyOn(document, 'createElement').mockImplementation((tag) => (tag === 'canvas' ? made : real(tag)));
    // a 2× screen: the map's own canvas holds two pixels per CSS pixel
    engine.snapshot = async () => ({ canvas: { width: 3200, height: 1800 }, complete });
    return made;
  }

  afterEach(() => vi.restoreAllMocks());

  it('files the picture the map drew, with its tilt, instead of a flat crop', async () => {
    const made = drawing();
    const capture = store({ tilt: () => 55, reliefScale: () => 2 });
    capture.run();
    await vi.waitFor(() => expect(api.post).toHaveBeenCalled());
    const [path, form] = api.post.mock.calls[0];
    expect(path).toBe('/api/cases/case-1/satellite/oblique');
    expect(form.get('pitch')).toBe('55');
    expect(form.get('exaggeration')).toBe('2');
    expect(form.get('bearing')).toBe('30');
    expect(form.get('provider')).toBe('esri-world-imagery');
    expect(form.get('imagery_date')).toBe('2024-05-01');
    // the centred 1200×675 frame, at the canvas's own density
    expect([made.width, made.height]).toEqual([2400, 1350]);
    expect(made.drawn[0].slice(1, 3)).toEqual([400, 225]);
    expect(form.get('relief_fallback')).toBe(null);
  });

  it('draws only the imagery on its relief, and keeps the zoom’s fraction', async () => {
    drawing();
    let kept = null;
    engine.snapshot = async ({ keep } = {}) => {
      kept = keep;
      return { canvas: { width: 3200, height: 1800 }, complete: true };
    };
    engine.exactZoom = () => 13.6274;
    engine.drewReliefFallback = () => true;
    engine.centreElevation = () => 711.9;
    const capture = store({ tilt: () => 60 });
    capture.run();
    await vi.waitFor(() => expect(api.post).toHaveBeenCalled());
    // the names, the borders and the analyst's layers each owe a credit of their own
    expect(['basemap-imagery', 'basemap-placenames-labels', 'my-layer-line'].map((id) => kept?.(id))).toEqual([
      true,
      false,
      false,
    ]);
    const form = api.post.mock.calls[0][1];
    expect(form.get('zoom')).toBe('13.63');
    // the fallback relief drew some of this ground, so the capture credits it
    expect(form.get('relief_fallback')).toBe('true');
    // the centred frame is the camera's own, its centre's height with it
    expect(form.get('elevation')).toBe('712');
  });

  it('waits for a settled map rather than filing half of it', async () => {
    drawing(false);
    const capture = store({ tilt: () => 40 });
    capture.run();
    await vi.waitFor(() => expect(notify).toHaveBeenCalledWith(expect.stringContaining('still loading'), 'warn', 6000));
    expect(api.post).not.toHaveBeenCalled();
  });

  it('keeps the stitched road for a map looking straight down', async () => {
    const capture = store({ tilt: () => 0 });
    capture.run();
    await vi.waitFor(() => expect(api.post).toHaveBeenCalled());
    expect(api.post.mock.calls[0][0]).toBe('/api/cases/case-1/satellite/capture');
  });
});

describe('a tilted view a plugin asked for', () => {
  let made;
  let snaps;
  function drawing(completes = [true]) {
    made = { width: 0, height: 0, drawn: [], getContext: () => ({ drawImage: (...args) => made.drawn.push(args) }), toBlob: (done) => done(new Blob(['png'])) };
    const real = document.createElement.bind(document);
    vi.spyOn(document, 'createElement').mockImplementation((tag) => (tag === 'canvas' ? made : real(tag)));
    snaps = 0;
    engine.snapshot = async () => ({ canvas: { width: 3200, height: 1800 }, complete: completes[Math.min(snaps++, completes.length - 1)] });
  }
  afterEach(() => vi.restoreAllMocks());

  it('files the imagery on its relief alone, framed on the middle, with no pin and no layers', async () => {
    drawing();
    prefs.captureLayers = true;
    api.post = vi.fn(async () => ({ path: 'media/sat_9.png', entity: { id: 'e9' } }));
    const capture = store({ tilt: () => 60, layered: () => ({ ids: ['places'], paint: vi.fn() }) });
    expect(await capture.fileView({ caseId: 'case-1', width: 1000, height: 500 })).toEqual({ path: 'media/sat_9.png', entity: { id: 'e9' } });
    const [path, form] = api.post.mock.calls[0];
    expect(path).toBe('/api/cases/case-1/satellite/oblique');
    expect(form.get('pitch')).toBe('60');
    expect(form.get('layers')).toBe(null);
    expect([made.width, made.height]).toEqual([2000, 1000]);
    expect(made.drawn).toHaveLength(1);
    expect(made.drawn[0].slice(1, 3)).toEqual([600, 400]);
    expect(capture.busy).toBe(false);
  });

  it('shrinks a frame wider than the map, and waits again for a map still loading', async () => {
    drawing([false, true]);
    api.post = vi.fn(async () => ({ path: 'media/sat_9.png', entity: { id: 'e9' } }));
    const capture = store({ tilt: () => 45 });
    await capture.fileView({ caseId: 'case-1', width: 2400, height: 900 });
    expect(snaps).toBe(2);
    expect([made.width, made.height]).toEqual([3200, 1200]);
  });

  it('goes to the case it was asked for, whichever is open by then', async () => {
    drawing();
    api.post = vi.fn(async () => ({ path: 'media/sat_9.png', entity: { id: 'e9' } }));
    const ensureCase = vi.fn(async () => ({ id: 'other-case' }));
    await store({ tilt: () => 60, ensureCase }).fileView({ caseId: 'asked-case' });
    expect(api.post.mock.calls[0][0]).toBe('/api/cases/asked-case/satellite/oblique');
    expect(ensureCase).not.toHaveBeenCalled();
  });

  it('files nothing once the view is no longer the one asked for, on a later try or as it is filed', async () => {
    // moved while the map still loaded: the second try draws nothing
    drawing([false, true]);
    const capture = store({ tilt: () => 60 });
    await expect(capture.fileView({ caseId: 'c', refused: () => (snaps ? 'moved' : null) })).rejects.toThrow('moved');
    expect(snaps).toBe(1);
    // moved while the picture was drawn: it is not filed
    drawing();
    const asks = [null, 'moved'];
    await expect(capture.fileView({ caseId: 'c', refused: () => asks.shift() })).rejects.toThrow('moved');
    expect(snaps).toBe(1);
    expect(api.post).not.toHaveBeenCalled();
    expect(capture.busy).toBe(false);
  });

  it('asks the plugin last, and files only on a yes', async () => {
    drawing();
    api.post = vi.fn(async () => ({ path: 'media/sat_9.png', entity: { id: 'e9' } }));
    const capture = store({ tilt: () => 60 });
    await expect(capture.fileView({ caseId: 'c', before: async () => false })).rejects.toThrow('called off');
    expect(api.post).not.toHaveBeenCalled();
    const before = vi.fn(async () => {
      expect(made.drawn).toHaveLength(2);
      return true;
    });
    await capture.fileView({ caseId: 'c', before });
    expect(before).toHaveBeenCalledTimes(1);
    expect(api.post).toHaveBeenCalledTimes(1);
  });

  it('gives up on a plugin that never answers, and the button works again', async () => {
    drawing();
    vi.useFakeTimers();
    try {
      const capture = store({ tilt: () => 60 });
      const filed = expect(capture.fileView({ caseId: 'c', before: () => new Promise(() => {}) })).rejects.toThrow('did not answer in time');
      await vi.advanceTimersByTimeAsync(LAST_WORD_MS);
      await filed;
      expect(api.post).not.toHaveBeenCalled();
      expect(capture.busy).toBe(false);
    } finally {
      vi.useRealTimers();
    }
  });

  it('refuses a flat map, a widget basemap, a map that never settles and a capture under way', async () => {
    drawing([false]);
    await expect(store({ tilt: () => 0 }).fileView()).rejects.toThrow('The map is not tilted');
    basemap = WIDGET;
    await expect(store({ tilt: () => 60 }).fileView()).rejects.toThrow('cannot be captured in 3D');
    basemap = TILES;
    const capture = store({ tilt: () => 60 });
    await expect(capture.fileView({ tries: 2 })).rejects.toThrow('still loading');
    expect(snaps).toBe(2);
    expect(api.post).not.toHaveBeenCalled();
    engine.snapshot = () => new Promise(() => {});
    void capture.fileView();
    await expect(capture.fileView()).rejects.toThrow('already running');
  });
});

describe('a tilted view over billed imagery', () => {
  afterEach(() => vi.restoreAllMocks());

  it('names the free provider that drew the far ground', async () => {
    const real = document.createElement.bind(document);
    vi.spyOn(document, 'createElement').mockImplementation((tag) =>
      tag === 'canvas'
        ? { width: 0, height: 0, getContext: () => ({ drawImage() {} }), toBlob: (done) => done(new Blob(['png'])) }
        : real(tag)
    );
    engine.snapshot = async () => ({ canvas: { width: 1600, height: 900 }, complete: true });
    const capture = store({ tilt: () => 50, farProvider: () => 'esri-world-imagery' });
    capture.run();
    await vi.waitFor(() => expect(api.post).toHaveBeenCalled());
    expect(api.post.mock.calls[0][1].get('far_provider')).toBe('esri-world-imagery');
  });
});

describe('a capture taken with the layers on the map', () => {
  /**
   * The tick takes the map as drawn: imagery, overlays, the analyst's layers and the
   * case's marks, credited and recorded, so the picture is never read as the imagery
   * alone. It goes down the road that files the map's own drawing.
   */
  let made;
  let snapped;
  function drawing() {
    made = { width: 0, height: 0, drawn: [], getContext: () => ctx, toBlob: (done) => done(new Blob(['png'])) };
    const ctx = { drawImage: (...args) => made.drawn.push(args) };
    made.ctx = ctx;
    const real = document.createElement.bind(document);
    vi.spyOn(document, 'createElement').mockImplementation((tag) => (tag === 'canvas' ? made : real(tag)));
    snapped = [];
    engine.snapshot = async (options) => {
      snapped.push(options);
      return { canvas: { width: 3200, height: 1800 }, complete: true };
    };
    engine.exactZoom = () => 16.4;
  }
  const LAID = (paint = vi.fn()) => ({
    ids: ['boundaries', 'added', 'places', 'leads'],
    names: ['Front line'],
    credits: 'OpenFreeMap © OpenMapTiles · Front line — geoconfirmed.org',
    paint,
  });

  beforeEach(() => {
    pin = { style: 'none', at: null };
  });
  afterEach(() => vi.restoreAllMocks());

  it('starts off, and is remembered in settings the moment it is ticked', async () => {
    const capture = store();
    expect(capture.layers).toBe(false);
    capture.layers = true;
    await vi.waitFor(() => expect(api.put).toHaveBeenCalled());
    expect(api.put.mock.calls[0]).toEqual(['/api/settings/prefs', { capture_layers: true }]);
    expect(capture.layers).toBe(true);
  });

  it('leaves a flat capture on the stitched road while it is off', async () => {
    const laid = vi.fn(() => LAID());
    const capture = store({ layered: laid });
    capture.run();
    await vi.waitFor(() => expect(api.post).toHaveBeenCalled());
    expect(api.post.mock.calls[0][0]).toBe('/api/cases/case-1/satellite/capture');
    expect(laid).not.toHaveBeenCalled();
  });

  it('files the map as drawn, its layers named and credited, the marks painted on', async () => {
    drawing();
    prefs.captureLayers = true;
    const paint = vi.fn();
    const capture = store({ layered: () => LAID(paint) });
    capture.run();
    await vi.waitFor(() => expect(api.post).toHaveBeenCalled());
    const [path, form] = api.post.mock.calls[0];
    expect(path).toBe('/api/cases/case-1/satellite/oblique');
    // every layer on the map, not the ground alone
    expect(snapped[0]).toEqual({ laid: true });
    expect(form.get('pitch')).toBe('0');
    expect(JSON.parse(form.get('layers'))).toEqual(['boundaries', 'added', 'places', 'leads']);
    expect(JSON.parse(form.get('layer_names'))).toEqual(['Front line']);
    expect(form.get('credits')).toBe('OpenFreeMap © OpenMapTiles · Front line — geoconfirmed.org');
    expect(form.get('zoom')).toBe('16.4');
    // the marks are painted onto the very crop that is filed, at its density
    const rect = { x: 200, y: 112.5, w: 1200, h: 675 };
    expect(paint).toHaveBeenCalledWith(made.ctx, { rect, scale: 2 });
    expect([made.width, made.height]).toEqual([2400, 1350]);
    expect(notify).toHaveBeenCalledWith('Captured with its layers & filed', 'ok');
  });

  it('carries the scale bar looking straight down, with the picture’s density, and never tilted', async () => {
    drawing();
    prefs.captureLayers = true;
    prefs.captureScaleNorth = true;
    const flat = store({ layered: () => LAID() });
    flat.run();
    await vi.waitFor(() => expect(api.post).toHaveBeenCalled());
    expect(api.post.mock.calls[0][1].get('scale_north')).toBe('true');
    expect(api.post.mock.calls[0][1].get('device_scale')).toBe('2');

    const tilted = store({ layered: () => LAID(), tilt: () => 45 });
    tilted.run();
    await vi.waitFor(() => expect(api.post).toHaveBeenCalledTimes(2));
    expect(api.post.mock.calls[1][1].get('pitch')).toBe('45');
    expect(api.post.mock.calls[1][1].get('scale_north')).toBe(null);
  });

  it('says the 3D view drew the heights, even looking straight down', async () => {
    drawing();
    prefs.captureLayers = true;
    engine.globe = {};
    const capture = store({ layered: () => LAID() });
    capture.run();
    await vi.waitFor(() => expect(api.post).toHaveBeenCalled());
    expect(api.post.mock.calls[0][1].get('relief')).toBe('true');
    delete engine.globe;
  });

  it('takes the imagery alone when nothing is laid on it', async () => {
    prefs.captureLayers = true;
    const capture = store({ layered: () => ({ ids: [] }) });
    capture.run();
    await vi.waitFor(() => expect(api.post).toHaveBeenCalled());
    expect(api.post.mock.calls[0][0]).toBe('/api/cases/case-1/satellite/capture');
  });

  it('paints the analyst’s marker where a stitched capture burns it', async () => {
    drawing();
    prefs.captureLayers = true;
    pin = { style: 'crosshair', at: null };
    const ctx = made.ctx;
    const calls = [];
    for (const name of ['save', 'restore', 'translate', 'scale', 'beginPath', 'moveTo', 'lineTo', 'stroke', 'arc']) {
      ctx[name] = (...args) => calls.push([name, ...args]);
    }
    const capture = store({ layered: () => LAID() });
    capture.run();
    await vi.waitFor(() => expect(api.post).toHaveBeenCalled());
    // the middle of the 1200×675 frame, at the picture's density
    expect(calls).toContainEqual(['translate', 1200, 675]);
  });

  it('puts an area in a note with its layers too', async () => {
    drawing();
    prefs.captureLayers = true;
    api.post = vi.fn(async () => ({ entity: { id: 'cap-1' }, reused: false }));
    const capture = store({ layered: () => LAID() });
    const waiting = capture.takeForNote();
    drawBox(capture, 100, 100, 500, 400);
    await waiting;
    const [path, form] = api.post.mock.calls[0];
    expect(path).toBe('/api/cases/case-1/satellite/oblique');
    expect(form.get('reuse')).toBe('true');
    expect(JSON.parse(form.get('layers'))).toContain('places');
  });
});
