import { describe, expect, it, vi } from 'vitest';

vi.mock('../api.js', () => ({ api: { post: vi.fn(), get: vi.fn() } }));

const {
  ABOVE_QUESTION,
  aboveCards,
  aboveWhere,
  affineOf,
  canvasSize,
  drawFrame,
  FRAME_CHECK,
  FRAME_PX,
  frameBounds,
  frameLayer,
  frameMesh,
  hasPose,
  isAffine,
  matchLine,
  MESH_CELLS,
  verifyBody,
  zoomFor,
  answerOf,
  CARD_ASPECT,
  CARDS_MAX,
  CHECK_NEAR_M,
  cardBounds,
  cardPicture,
  checkOf,
  cluesToLook,
  createCloserApi,
  doneLine,
  firstOpen,
  keyAction,
  lookBody,
  progressLine,
  question,
  rankOf,
  readCards,
  SPOTS_MAX,
  stateOf,
  step,
  tally,
  tileSrc,
  typing,
  whereLine,
  worldPixel,
} = await import('./closer.js');

const CLUES = [
  { id: 'r', kind: 'road', bearing: -20, slack: 3, band: 'near', seen: true },
  { id: 't', kind: 'tower', bearing: 5, slack: 3, band: 'mid', seen: true },
  { id: 'w', kind: 'water', side: 'left', band: 'near', seen: false },
  { id: 'b', kind: 'buildings', bearing: 12, slack: 3, band: 'near', seen: true },
  { id: 'f', kind: 'field', bearing: 0, slack: 3, band: 'far', seen: true },
];

const spot = (states, extra = {}) => ({
  lat: 13.6,
  lon: 44.0,
  heading: 212,
  clues: Object.entries(states).map(([id, state]) => ({ id, state })),
  ...extra,
});

describe('what to look for', () => {
  it('reads a state, and a result without states by its ok', () => {
    const one = { clues: [{ id: 'a', state: 'against' }, { id: 'b', ok: true }, { id: 'c', ok: false }] };
    expect(stateOf(one, 'a')).toBe('against');
    expect(stateOf(one, 'b')).toBe('found');
    expect(stateOf(one, 'c')).toBe('unknown');
    expect(stateOf(one, 'gone')).toBe('unknown');
  });

  it('asks what the map could not tell first, then what it says against, then what it found, never what was said none of', () => {
    const at = spot({ r: 'against', t: 'unknown', w: 'unknown', b: 'found', f: 'checked' });
    // the map can be wrong either way: what it found is confirmed too, last
    expect(cluesToLook(at, CLUES)).toEqual(['t', 'f', 'r', 'b']);
    expect(cluesToLook(spot({}), CLUES)).toEqual(['r', 't', 'b', 'f']);
  });

  it('asks only the clues a place was opened on, in their order, whatever the map said there', () => {
    // a place one clue short carries no states: only the clue it misses is asked
    expect(cluesToLook(spot({}, { ids: ['t'] }), CLUES)).toEqual(['t']);
    expect(cluesToLook(spot({ r: 'found', b: 'found' }, { ids: ['b', 'gone', 'w', 'r'] }), CLUES)).toEqual(['b', 'r']);
    expect(cluesToLook(spot({}, { ids: [] }), CLUES)).toEqual([]);
    const { body } = lookBody([spot({}, { ids: ['t'] }), spot({ t: 'found', b: 'found', f: 'found' }, { lat: 13.61 })], CLUES);
    expect(body.spots.map((one) => one.ids)).toEqual([['t'], ['r', 't', 'b', 'f']]);
  });

  it('numbers a place by its own rank, else by its place in the list', () => {
    expect(rankOf({ rank: 4 }, 0)).toBe(4);
    expect(rankOf({}, 2)).toBe(3);
    const all = [{ lat: 1, lon: 1, heading: 0 }, { lat: 2, lon: 2, heading: 90 }];
    expect(rankOf({ lat: 2, lon: 2, heading: 90 }, 0, all)).toBe(2);
    expect(rankOf({ lat: 3, lon: 3, heading: 0 }, 0, all)).toBe(1);
  });
});

describe('the body asked', () => {
  it('sends the places best first with their clues, every clue found included, skipping those with nothing to look for or no heading', () => {
    const spots = [
      spot({ r: 'found', t: 'found', b: 'found', f: 'found' }),
      spot({ t: 'unknown', r: 'found', b: 'found', f: 'found' }, { lat: 13.61 }),
      spot({}, { heading: null }),
      spot({ r: 'against', t: 'found', b: 'found', f: 'found' }, { lat: 13.62 }),
      spot({}, { lat: 13.63, ids: [] }),
    ];
    const { body, asked } = lookBody(spots, CLUES);
    expect(asked).toEqual([0, 1, 3]);
    expect(body.clues).toBe(CLUES);
    expect(body.spots).toEqual([
      { lat: 13.6, lon: 44.0, heading: 212, ids: ['r', 't', 'b', 'f'] },
      { lat: 13.61, lon: 44.0, heading: 212, ids: ['t', 'r', 'b', 'f'] },
      { lat: 13.62, lon: 44.0, heading: 212, ids: ['r', 't', 'b', 'f'] },
    ]);
  });

  it('stops at the cards one look takes, and at the places', () => {
    const many = Array.from({ length: 40 }, (_, i) => spot({}, { lat: 13 + i / 100 }));
    const { body, asked } = lookBody(many, CLUES);
    const count = body.spots.reduce((sum, one) => sum + one.ids.length, 0);
    expect(count).toBe(CARDS_MAX);
    expect(asked.length).toBe(CARDS_MAX / 4);
    expect(lookBody(many, CLUES, { most: 6 }).body.spots.map((one) => one.ids.length)).toEqual([4, 2]);
    const single = Array.from({ length: 40 }, (_, i) => spot({}, { lat: 13 + i / 100, ids: ['t'] }));
    expect(lookBody(single, CLUES).asked.length).toBe(SPOTS_MAX);
  });

  it('asks nothing when there is nothing to look at', () => {
    expect(lookBody([spot({ r: 'found' }, { heading: null }), spot({}, { ids: ['w'] })], CLUES)).toEqual({ body: null, asked: [] });
  });

  it('reads the cards back onto the places asked', () => {
    const cards = readCards({ cards: [{ spot: 0, clue: 't', bbox: [0, 0, 1, 1] }, { spot: 1, clue: 'r', bbox: [0, 0, 1, 1] }, { spot: 5, clue: 'r', bbox: [] }] }, [3, 7]);
    expect(cards.map((card) => [card.at, card.clue])).toEqual([
      [3, 't'],
      [7, 'r'],
    ]);
    expect(new Set(cards.map((card) => card.key)).size).toBe(2);
    expect(readCards(null, [])).toEqual([]);
  });

  it('posts to the route', async () => {
    const post = vi.fn(async () => ({ cards: [] }));
    await createCloserApi({ post }).cards({ clues: [], spots: [] });
    expect(post).toHaveBeenCalledWith('/api/landmarks/closer', { clues: [], spots: [] });
  });
});

describe('the answers', () => {
  const at = { lat: 13.6, lon: 44.0 };

  it('makes a check of an answer', () => {
    expect(checkOf(at, 't', 'yes')).toEqual({ lat: 13.6, lon: 44.0, clue: 't', verdict: 'yes' });
  });

  it('reads the check of that clue at the place back as the answer', () => {
    const checks = [
      { lat: 13.60003, lon: 44.0, clue: 't', verdict: 'no' }, // about 3 m north
      { lat: 13.600001, lon: 44.0, clue: 't', verdict: 'yes' }, // a tenth of a metre: the nearest
      { lat: 13.6, lon: 44.0, clue: 'r', verdict: 'no' },
      { lat: 13.6001, lon: 44.0, clue: 'b', verdict: 'yes' }, // 11 m off: another place
      { lat: 13.6, lon: 44.0, clue: 'f', verdict: 'maybe' },
    ];
    expect(answerOf(checks, at, 't')).toBe('yes');
    expect(answerOf(checks, at, 'r')).toBe('no');
    expect(answerOf(checks, at, 'b')).toBeNull();
    expect(answerOf(checks, at, 'f')).toBeNull();
    expect(answerOf(undefined, at, 't')).toBeNull();
  });

  it('holds the same place as the store does', async () => {
    const { CHECK_SAME_M } = await import('../../tools/landmarks/state.svelte.js');
    expect(CHECK_NEAR_M).toBe(CHECK_SAME_M);
  });

  it('counts them', () => {
    expect(tally(['yes', null, 'no', 'yes', null])).toEqual({ yes: 2, no: 1, open: 2 });
    expect(doneLine({ yes: 2, no: 1, open: 2 })).toBe('2 yes, 1 no, 2 left open.');
    expect(doneLine({ yes: 3, no: 0, open: 0 })).toBe('3 yes, 0 no.');
  });
});

describe('the keyboard', () => {
  it('answers with Y and N, skips with the right arrow and goes back with the left', () => {
    expect(keyAction({ key: 'y' })).toBe('yes');
    expect(keyAction({ key: 'Y' })).toBe('yes');
    expect(keyAction({ key: 'n' })).toBe('no');
    expect(keyAction({ key: 'ArrowRight' })).toBe('skip');
    expect(keyAction({ key: 'ArrowLeft' })).toBe('back');
    expect(keyAction({ key: 'x' })).toBeNull();
    expect(keyAction({ key: 'y', ctrlKey: true })).toBeNull();
    expect(keyAction({ key: 'n', metaKey: true })).toBeNull();
    expect(keyAction(null)).toBeNull();
  });

  it('leaves a field being typed in alone', () => {
    expect(typing({ tagName: 'INPUT' })).toBe(true);
    expect(typing({ tagName: 'TEXTAREA' })).toBe(true);
    expect(typing({ tagName: 'DIV', isContentEditable: true })).toBe(true);
    expect(typing({ tagName: 'BUTTON' })).toBe(false);
    expect(typing(null)).toBe(false);
  });

  it('moves on after an answer or a skip, to done past the last, and back one at a time', () => {
    expect(step(0, 'yes', 3)).toBe(1);
    expect(step(1, 'skip', 3)).toBe(2);
    expect(step(2, 'no', 3)).toBe(3);
    expect(step(3, 'yes', 3)).toBe(3);
    expect(step(3, 'back', 3)).toBe(2);
    expect(step(0, 'back', 3)).toBe(0);
    expect(step(1, null, 3)).toBe(1);
  });

  it('opens on the first card not answered, and says where it is', () => {
    expect(firstOpen(['yes', 'no', null, 'yes'])).toBe(2);
    expect(firstOpen(['yes', 'no'])).toBe(0);
    expect(firstOpen([])).toBe(0);
    expect(progressLine(11, 25)).toBe('12 of 25');
    expect(progressLine(25, 25)).toBe('25 of 25');
    expect(progressLine(0, 0)).toBe('');
  });
});

describe('the words', () => {
  it('asks after the clue by name and says where the card looks from', () => {
    const clues = [{ id: 'a', kind: 'tower' }, { id: 'b', kind: 'tower' }];
    expect(question({ clue: 'b' }, clues)).toBe('Do you see the second tower in the outline?');
    expect(question({ clue: 'a' }, [{ id: 'a', kind: 'worship' }])).toBe('Do you see the place of worship in the outline?');
    expect(whereLine({ reach_m: [150, 4000] }, { heading: 212 }, 3)).toBe('Spot 3, facing 212° SW · 150 m to 4 km away');
    expect(whereLine({ reach_m: [0, 600] }, { heading: null }, 1)).toBe('Spot 1 · up to 600 m away');
  });
});

describe('a card picture', () => {
  const card = { zoom: 15, bbox: [13.59, 43.99, 13.6, 44.0], centre: [13.595, 43.995], polygon: [[13.59, 43.99], [13.6, 43.99], [13.6, 44.0]], shape: null };

  it('lays the tiles that cover the box, padded and widened to the card', () => {
    const picture = cardPicture(card, { lat: 13.6, lon: 44.0 });
    expect(picture.width / picture.height).toBeCloseTo(CARD_ASPECT, 2);
    const nw = worldPixel(13.6, 43.99, 15);
    const se = worldPixel(13.59, 44.0, 15);
    expect(picture.width).toBeGreaterThan(se.x - nw.x);
    // every part of the picture is under a tile
    const covered = (u, v) => picture.tiles.some((t) => u >= t.left && u <= t.left + t.width && v >= t.top && v <= t.top + t.height);
    for (const u of [0, 0.5, 1]) for (const v of [0, 0.5, 1]) expect(covered(u, v)).toBe(true);
    expect(picture.tiles.every((t) => t.z === 15)).toBe(true);
    expect(new Set(picture.tiles.map((t) => t.key)).size).toBe(picture.tiles.length);
  });

  it('places the outline, the place when it is on the picture, and the ray to the middle', () => {
    const picture = cardPicture(card, { lat: 13.6, lon: 44.0 });
    const points = picture.outline.split(' ').map((p) => p.split(',').map(Number));
    expect(points).toHaveLength(3);
    for (const [x, y] of points) {
      expect(x).toBeGreaterThanOrEqual(0);
      expect(x).toBeLessThanOrEqual(picture.width);
      expect(y).toBeGreaterThanOrEqual(0);
      expect(y).toBeLessThanOrEqual(picture.height);
    }
    // the north-east corner is the place: up and right of the middle
    expect(picture.eye.x).toBeGreaterThan(picture.width / 2);
    expect(picture.eye.y).toBeLessThan(picture.height / 2);
    expect(picture.ray.to.x).toBeCloseTo(picture.width / 2, 0);
    expect(cardPicture(card, { lat: 14.5, lon: 44.0 }).eye).toBeNull();
    expect(cardPicture({ ...card, shape: { kind: 'line', points: [[13.59, 43.99], [13.6, 44.0]] } }, null).shape.kind).toBe('line');
  });

  it('wraps a tile across the antimeridian', () => {
    const picture = cardPicture({ zoom: 12, bbox: [0, 179.99, 0.01, 180.02], polygon: [], centre: [0.005, 180.0] }, null);
    expect(picture.tiles.every((t) => t.x >= 0 && t.x < 2 ** 12)).toBe(true);
  });

  it('asks the app tile route, and frames the map on the box', () => {
    expect(tileSrc('esri-world-imagery', { z: 15, x: 3, y: 4 })).toBe('/api/tiles/esri-world-imagery/15/3/4');
    expect(cardBounds(card)).toEqual({ south: 13.59, west: 43.99, north: 13.6, east: 44.0 });
  });
});

// -- from above -----------------------------------------------------------------------------------

const { layAt } = await import('./above/pattern.js');

/** A frame 400 by 300 looking straight down, `k` metres a pixel, its top facing `turn` (closer.py tests' `nadir`). */
function nadir(k = 0.5, turn = 30) {
  const t = (turn * Math.PI) / 180;
  const up = [Math.sin(t), Math.cos(t)];
  const right = [Math.cos(t), -Math.sin(t)];
  const a = [k * 400 * right[0], k * 400 * right[1]];
  const b = [-k * 300 * up[0], -k * 300 * up[1]];
  const c = [-0.5 * a[0] - 0.5 * b[0], -0.5 * a[1] - 0.5 * b[1]];
  return [
    [a[0], b[0], c[0]],
    [a[1], b[1], c[1]],
    [0, 0, 1],
  ];
}
const UV = [
  [0, 0],
  [1, 0],
  [1, 1],
  [0, 1],
];
const flat = (ground = nadir(), extra = {}) => {
  const spot = { lat: 13.6, lon: 44.0, turn: 30, height_m: 85, found: 5, of: 7, ground, frame_uv: UV, ...extra };
  spot.frame = UV.map((uv) => layAt(spot, uv)).map(({ lat, lon }) => [lat, lon]);
  return spot;
};
/** The same frame seen leaning: its far edge farther than its near one. */
const leaning = () => {
  const g = nadir();
  return flat([g[0], g[1], [0, -0.6, 1]]);
};

describe('cards from above', () => {
  it('reads a pose, and an affine one as a frame looking straight down', () => {
    expect(hasPose(flat())).toBe(true);
    expect(hasPose({ ...flat(), ground: [[1, 0, 0], [0, 1, 0]] })).toBe(false);
    expect(hasPose({ ...flat(), frame_uv: UV.slice(0, 3) })).toBe(false);
    expect(isAffine(nadir())).toBe(true);
    expect(isAffine(leaning().ground)).toBe(false);
  });

  it('meshes a straight-down frame with one cell and a leaning one finely, each vertex laid by the pose', () => {
    const straight = frameMesh(flat());
    expect(straight.size).toBe(2);
    expect(straight.points.map((p) => [p.at.lat, p.at.lon])).toEqual([flat().frame[0], flat().frame[1], flat().frame[3], flat().frame[2]]);
    const lean = frameMesh(leaning());
    expect(lean.size).toBe(MESH_CELLS + 1);
    const middle = lean.points[(MESH_CELLS / 2) * (MESH_CELLS + 1) + MESH_CELLS / 2];
    expect(middle.uv).toEqual([0.5, 0.5]);
    expect(middle.at).toEqual(layAt(leaning(), [0.5, 0.5]));
  });

  it('makes a card a place, its outline the laid frame, left out when it has no pose', () => {
    const cards = aboveCards([flat(), { lat: 1, lon: 1 }, leaning()]);
    expect(cards.map((card) => [card.at, card.clue, card.above])).toEqual([
      [0, FRAME_CHECK, true],
      [2, FRAME_CHECK, true],
    ]);
    const [card] = cards;
    expect(card.polygon).toEqual(flat().frame);
    const [south, west, north, east] = card.bbox;
    for (const [lat, lon] of flat().frame) {
      expect(lat).toBeGreaterThanOrEqual(south - 1e-12);
      expect(lat).toBeLessThanOrEqual(north + 1e-12);
      expect(lon).toBeGreaterThanOrEqual(west - 1e-12);
      expect(lon).toBeLessThanOrEqual(east + 1e-12);
    }
    const nw = worldPixel(north, west, card.zoom);
    const se = worldPixel(south, east, card.zoom);
    expect(Math.max(se.x - nw.x, se.y - nw.y)).toBeLessThanOrEqual(256);
    expect(Math.max(se.x - nw.x, se.y - nw.y)).toBeGreaterThan(128);
    expect(aboveCards(Array.from({ length: 80 }, () => flat())).length).toBe(CARDS_MAX);
  });

  it('reads a card zoom as the engine does: the deepest whose box fits the card', () => {
    expect(zoomFor(0, 1, 1)).toBe(18);
    expect(zoomFor(0, 1e7, 1)).toBe(10);
    const zoom = zoomFor(45, 2000, 800);
    const px = (2000 / (156543.03392 * Math.cos(Math.PI / 4))) * 2 ** zoom;
    expect(px).toBeLessThanOrEqual(256);
    expect(px).toBeGreaterThan(128);
  });

  it('sizes the frame canvas as its box runs on the map', () => {
    const box = frameBounds(flat());
    const size = canvasSize(box);
    expect(Math.max(size.width, size.height)).toBe(FRAME_PX);
    const nw = worldPixel(box.north, box.west, 20);
    const se = worldPixel(box.south, box.east, 20);
    expect(size.width / size.height).toBeCloseTo((se.x - nw.x) / (se.y - nw.y), 2);
  });

  it('places the frame on a card picture', () => {
    const [card] = aboveCards([flat()]);
    const picture = cardPicture(card, flat(), { overlay: frameBounds(flat()) });
    expect(picture.overlay.left).toBeGreaterThan(0);
    expect(picture.overlay.left + picture.overlay.width).toBeLessThan(1);
    expect(picture.overlay.top).toBeGreaterThan(0);
    expect(cardPicture(card, flat()).overlay).toBeNull();
  });
});

describe('the frame drawn', () => {
  it('finds the affine taking three points onto three others', () => {
    const m = affineOf([[0, 0], [10, 0], [0, 10]], [[5, 5], [25, 5], [5, 15]]);
    const apply = ([x, y]) => [m[0] * x + m[2] * y + m[4], m[1] * x + m[3] * y + m[5]];
    expect(apply([10, 10])).toEqual([25, 15]);
    expect(affineOf([[0, 0], [1, 1], [2, 2]], [[0, 0], [1, 0], [0, 1]])).toBeNull();
  });

  /** A canvas that keeps what is drawn on it. */
  function fakeCanvas(width = 400, height = 300) {
    const calls = [];
    const ctx = new Proxy({}, { get: (_, name) => (...args) => calls.push([name, ...args]) });
    return { width, height, calls, getContext: () => ctx };
  }

  it('lays a straight-down frame with two triangles whose transforms land its corners on the box', () => {
    const spot = flat();
    const box = frameBounds(spot);
    const canvas = fakeCanvas(...Object.values(canvasSize(box, 400)));
    const image = { naturalWidth: 4000, naturalHeight: 3000 };
    expect(drawFrame(canvas, image, spot)).toBe(true);
    const drawn = canvas.calls.filter(([name]) => name === 'drawImage');
    expect(drawn).toHaveLength(2);
    const transforms = canvas.calls.filter(([name, ...m]) => name === 'setTransform' && !(m[0] === 1 && m[1] === 0 && m[2] === 0 && m[3] === 1));
    expect(transforms).toHaveLength(2);
    const [, a, b, c, d, e, f] = transforms[0];
    const onCanvas = (x, y) => [a * x + c * y + e, b * x + d * y + f];
    // the image's top left lands where the frame's top left lies on the canvas
    const nw = worldPixel(box.north, box.west, 20);
    const se = worldPixel(box.south, box.east, 20);
    const corner = worldPixel(spot.frame[0][0], spot.frame[0][1], 20);
    const want = [((corner.x - nw.x) / (se.x - nw.x)) * canvas.width, ((corner.y - nw.y) / (se.y - nw.y)) * canvas.height];
    const got = onCanvas(0, 0);
    expect(got[0]).toBeCloseTo(want[0], 3);
    expect(got[1]).toBeCloseTo(want[1], 3);
  });

  it('lays a leaning frame through the fine mesh, and draws nothing without a canvas or a picture', () => {
    const canvas = fakeCanvas();
    expect(drawFrame(canvas, { width: 400, height: 300 }, leaning())).toBe(true);
    expect(canvas.calls.filter(([name]) => name === 'drawImage')).toHaveLength(2 * MESH_CELLS * MESH_CELLS);
    expect(drawFrame({ getContext: () => null }, { width: 1, height: 1 }, flat())).toBe(false);
    expect(drawFrame(fakeCanvas(), { width: 0, height: 0 }, flat())).toBe(false);
    expect(drawFrame(fakeCanvas(), { width: 4, height: 3 }, { lat: 1, lon: 1 })).toBe(false);
  });

  it('lays the frame on the map under the shapes, its opacity and its blink the analyst s', () => {
    const layers = [{ id: 'basemap' }, { id: 'sfc-1-line' }];
    const sources = {};
    const map = {
      getStyle: () => ({ layers }),
      getLayer: (id) => layers.find((layer) => layer.id === id),
      getSource: (id) => sources[id],
      addSource: vi.fn((id, spec) => (sources[id] = { ...spec, updateImage: vi.fn() })),
      addLayer: vi.fn((spec, before) => layers.splice(layers.findIndex((layer) => layer.id === before), 0, { id: spec.id })),
      removeLayer: vi.fn((id) => layers.splice(layers.findIndex((layer) => layer.id === id), 1)),
      removeSource: vi.fn((id) => delete sources[id]),
      setLayoutProperty: vi.fn(),
      setPaintProperty: vi.fn(),
    };
    const layer = frameLayer({ impl: map });
    const box = { south: 1, west: 2, north: 3, east: 4 };
    expect(layer.show('data:image/png;base64,AA', box)).toBe(true);
    expect(map.addSource).toHaveBeenCalledWith('landmarks-frame', { type: 'image', url: 'data:image/png;base64,AA', coordinates: [[2, 3], [4, 3], [4, 1], [2, 1]] });
    expect(map.addLayer.mock.calls[0][1]).toBe('sfc-1-line');
    expect(map.addLayer.mock.calls[0][0].paint['raster-opacity']).toBe(0.75);
    layer.show('data:image/png;base64,BB', box);
    expect(sources['landmarks-frame'].updateImage).toHaveBeenCalledWith({ url: 'data:image/png;base64,BB', coordinates: [[2, 3], [4, 3], [4, 1], [2, 1]] });
    layer.opacity(0.3);
    expect(map.setPaintProperty).toHaveBeenLastCalledWith('landmarks-frame', 'raster-opacity', 0.3);
    layer.visible(false);
    expect(map.setLayoutProperty).toHaveBeenLastCalledWith('landmarks-frame', 'visibility', 'none');
    layer.destroy();
    expect(map.removeSource).toHaveBeenCalledWith('landmarks-frame');
    expect(frameLayer({}).show('x', box)).toBe(false);
  });
});

describe('the words from above, and a match', () => {
  it('asks after the frame and says where it lies', () => {
    expect(ABOVE_QUESTION).toBe('Does the frame fit the imagery here?');
    expect(aboveWhere(flat(), 3)).toBe('Spot 3 · top faces 30° NE · about 90 m up · 5 of 7 found');
    expect(aboveWhere({}, 1)).toBe('Spot 1');
  });

  it('says what a match found', () => {
    expect(matchLine(null)).toBe('');
    expect(matchLine({ asking: true })).toBe('Matching the frame against the imagery…');
    expect(matchLine({ error: 'The imagery could not be read here.' })).toBe('The imagery could not be read here.');
    expect(matchLine({ answer: { fits: true, inliers: 142, moved_m: 17.2 } })).toBe('Fits the imagery: 142 matching points, 17 m off.');
    expect(matchLine({ answer: { fits: true, inliers: 1, moved_m: 0.4 } })).toBe('Fits the imagery: 1 matching point.');
    expect(matchLine({ answer: { fits: false, inliers: 9 } })).toBe("Doesn't fit the imagery (9 matching points).");
  });

  it('asks a match of a case picture only, a video at its moment', () => {
    const spot = flat();
    expect(verifyBody('case-1', { path: 'media/drone.jpg', kind: 'image', at: 3 }, spot)).toEqual({
      case: 'case-1',
      picture: 'media/drone.jpg',
      spot: { lat: 13.6, lon: 44.0, ground: spot.ground, frame_uv: UV },
    });
    expect(verifyBody('case-1', { path: 'media/clip.mp4', kind: 'video', at: 12.5 }, spot).time).toBe(12.5);
    expect(verifyBody('case-1', { path: null, url: 'blob:x', kind: 'image' }, spot)).toBeNull();
    expect(verifyBody(null, { path: 'media/drone.jpg' }, spot)).toBeNull();
    expect(verifyBody('case-1', { path: 'media/drone.jpg' }, { lat: 1, lon: 1 })).toBeNull();
  });

  it('blinks with B, and keeps the keys on a slider', () => {
    expect(keyAction({ key: 'b' })).toBe('blink');
    expect(keyAction({ key: 'B' })).toBe('blink');
    expect(keyAction({ key: 'd' })).toBe('drawing');
    expect(keyAction({ key: 'D' })).toBe('drawing');
    expect(typing({ tagName: 'INPUT', type: 'range' })).toBe(false);
    expect(typing({ tagName: 'INPUT', type: 'text' })).toBe(true);
    expect(typing({ tagName: 'INPUT' })).toBe(true);
  });

  it('posts a match to its route', async () => {
    const post = vi.fn(async () => ({ fits: true }));
    await createCloserApi({ post }).verify({ case: 'c' });
    expect(post).toHaveBeenCalledWith('/api/landmarks/above/verify', { case: 'c' });
  });
});
