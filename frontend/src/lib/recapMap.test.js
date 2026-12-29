import { describe, expect, it, vi } from 'vitest';
import {
  BACKGROUNDS, MAP_HEIGHT, MAP_MAX_BYTES, MAP_WIDTH, MIN_SPREAD, MOST_SCENES, PREVIEW_HEIGHT, PREVIEW_WIDTH,
  buildRecapMap, creditLines, drawRecapMap, inCountry, mapKind, mapOptions, recapCredit, recapFit, recapKey, recapMapPreview, recapPlaces,
  recapTowns, scaleCorner, scenesFit, signBoxes, signing, townsBox,
} from './recapMap.js';
import { SIG_MARGIN, SIG_TEXT_SIZE } from './composer.js';
import { overlaps } from './recap/page.js';
import { recorder } from './recap/plan.fixture.js';

/**
 * The recap map of a video thread, drawn on a canvas that writes down what it is asked
 * to draw: how it is laid out is held in `recap/`'s own tests, these hold what goes in it.
 */

const slide = (name, lat, lon, extra = {}, row = {}) => ({
  name, title: name, row: { points: [{ lat, lon, coords: `${lat}, ${lon}` }], ...row }, ...extra,
});
const SLIDES = [
  slide('bridge', 16.05, 44.1, { moments: [{ start: 18, end: 49 }, { start: 5, end: 7 }] }, { place: 'Al Jawf, Yemen', footage: 'frames/bridge.jpg' }),
  slide('gate', 16.21, 44.32, { moments: [{ start: 60, end: null }] }),
  slide('village', 15.92, 44.55, { moments: [] }, { at: [40] }),
];
const PLACES = recapPlaces(SLIDES);
const PROVIDERS = [
  { id: BACKGROUNDS.satellite, attribution: 'Esri, Vantor, Earthstar Geographics, and the GIS User Community' },
  { id: BACKGROUNDS.map, attribution: '© OpenStreetMap contributors, openstreetmap.org/copyright' },
];
const TOWNS = { towns: [{ name: 'Al Hazm', lat: 16.1, lon: 44.4, country: 'Yemen', population: 30_000 }], attribution: '© GeoNames (CC BY 4.0)' };
const texts = (canvas) => canvas.calls.filter((c) => c.op === 'fillText').map((c) => String(c.args[0]));
/** The map drawn, its page and what was written on it. */
const draw = async (options = {}, deps = {}, places = PLACES) => {
  const { made, makeCanvas } = recorder();
  const drawn = await drawRecapMap(places, options, { providers: PROVIDERS, world: null, makeCanvas, ...deps });
  return { ...drawn, made, page: drawn.canvas, words: texts(drawn.canvas) };
};

describe('the places it pins', () => {
  it('numbers them as #scenes does, with their times in the video, their country and their footage', () => {
    expect(PLACES).toEqual([
      { number: 1, name: 'bridge', time: '0:05–0:07 +1', lat: 16.05, lon: 44.1, country: 'Yemen', footage: 'frames/bridge.jpg', hides: null, held: false, at: 6, moment: { start: 5, end: 7 } },
      { number: 2, name: 'gate', time: '1:00', lat: 16.21, lon: 44.32, country: '', footage: null, hides: null, held: false, at: 60, moment: { start: 60, end: null } },
      { number: 3, name: 'village', time: '', lat: 15.92, lon: 44.55, country: '', footage: null, hides: null, held: false, at: 40, moment: null },
    ]);
  });

  it('leaves off a place with no point, its number kept by the others', () => {
    const places = recapPlaces([SLIDES[0], { name: 'blank', row: { points: [{ coords: 'text' }] } }, SLIDES[2]]);
    expect(places.map((one) => one.number)).toEqual([1, 3]);
    expect(recapPlaces(null)).toEqual([]);
  });

  it('take the country of the nearest town where the case does not know theirs', () => {
    expect(inCountry(PLACES, TOWNS.towns).map((one) => one.country)).toEqual(['Yemen', 'Yemen', 'Yemen']);
    expect(inCountry(recapPlaces([slide('sea', 10, 60)]), TOWNS.towns)[0].country).toBe('');
  });
});

describe('what these places can show', () => {
  const again = slide('again', 16.05, 44.1);
  const few = recapPlaces(SLIDES);
  const many = recapPlaces(Array.from({ length: MOST_SCENES + 1 }, (_, i) => slide(`p${i}`, 16 + i * 0.1, 44)));

  it('says why when a map cannot tell them apart', () => {
    expect(recapFit([])).toEqual({ ok: false, why: 'none' });
    expect(recapFit(few.slice(0, 1))).toEqual({ ok: false, why: 'one' });
    // the same point twice is one place
    expect(recapFit(recapPlaces([SLIDES[0], again]))).toEqual({ ok: false, why: 'one' });
    expect(recapFit(recapPlaces([SLIDES[0], slide('next', 16.0501, 44.1001)]))).toEqual({ ok: false, why: 'close' });
    expect(recapFit(recapPlaces([SLIDES[0], slide('far', 16.05 + (MIN_SPREAD * 2) / 111_000, 44.1)]))).toEqual({ ok: true });
  });

  it('takes the scenes of up to six places, sharing a spot or not', () => {
    expect(scenesFit(few)).toEqual({ ok: true });
    expect(scenesFit(recapPlaces([SLIDES[0], again]))).toEqual({ ok: true });
    expect(scenesFit(many)).toEqual({ ok: false, why: 'many' });
    expect(scenesFit([])).toEqual({ ok: false, why: 'none' });
  });

  it('keeps the map, without them, of a video that has grown past six', () => {
    expect(mapKind(few, {})).toBe('map');
    expect(mapKind(few, { scenes: true })).toBe('scenes');
    expect(mapKind(many, { scenes: true })).toBe('map');
    expect(mapKind(recapPlaces([SLIDES[0], again]), {})).toBeNull();
    expect(mapKind(recapPlaces([SLIDES[0], again]), { scenes: true })).toBe('scenes');
  });
});

describe('what a map is made of', () => {
  const key = (options = {}, slides = SLIDES) => recapKey(recapPlaces(slides), options);
  const changed = (extra, row = {}) => [{ ...SLIDES[0], ...extra, row: { ...SLIDES[0].row, ...row } }, ...SLIDES.slice(1)];

  it('stays the same for the same places and choices, however the draft says them', () => {
    expect(key()).toBe(key({ background: 'satellite', line: false }, structuredClone(SLIDES)));
    expect(key()).toMatch(/^[0-9a-z]+$/);
  });

  it('is another once a choice, a place\'s number, time or point changes, or a place comes or goes', () => {
    const keys = [
      key(), key({ line: true }), key({ background: 'map' }),
      key({}, changed({ moments: [{ start: 18, end: 49 }] })),
      key({}, changed({}, { points: [{ lat: 16.05, lon: 44.10001 }] })),
      key({}, [SLIDES[1], SLIDES[0], SLIDES[2]]), key({}, SLIDES.slice(0, 2)), key({}, [...SLIDES, slide('pier', 16, 44)]),
    ];
    expect(new Set(keys).size).toBe(keys.length);
  });

  it('is another, with the scenes, once a picture or what its proof hides changes, and not without them', () => {
    const blurred = changed({}, { footage_hides: { size: [100, 100], boxes: [{ kind: 'blur', x: 1, y: 1, w: 9, h: 9 }] }, footage_held: true });
    const other = changed({}, { footage: 'frames/other.jpg' });
    expect(new Set([key({ scenes: true }), key({ scenes: true }, blurred), key({ scenes: true }, other)]).size).toBe(3);
    expect(new Set([key(), key({}, blurred), key({}, other)]).size).toBe(1);
  });
});

describe('the options', () => {
  it('reads what a draft keeps, anything unknown as the default, one from before the scenes without them', () => {
    expect(mapOptions()).toEqual({ background: 'satellite', scenes: false, line: false, signature: false, mark: false });
    expect(mapOptions({ background: 'map', line: true, signature: 'yes', mark: true })).toEqual({ background: 'map', scenes: false, line: true, signature: false, mark: true });
    expect(mapOptions({ background: 'mars', scenes: true })).toMatchObject({ background: 'satellite', scenes: true });
  });

  it('puts the scale in the bottom left corner, or the right one when the signature takes the left', () => {
    expect(scaleCorner()).toBe('bl');
    expect(scaleCorner({ logo: { anchor: 'br' }, text: { anchor: 'br' } })).toBe('bl');
    expect(scaleCorner({ logo: null, text: { anchor: 'bl' } })).toBe('br');
    // a signature split over both bottom corners leaves the scale where it was
    expect(scaleCorner({ logo: { anchor: 'bl' }, text: { anchor: 'br' } })).toBe('bl');
  });

  it('signs with what the analyst has, as their default proof style sets it, the mark in the top right corner', () => {
    const style = { signatureText: { anchor: 'bl', size: 30 }, azimutMark: { anchor: 'tl', show: 'logo', size: 40 } };
    expect(signing({ signature: true, mark: true }, { style, handle: '@desk' })).toEqual({
      logo: null, text: style.signatureText, mark: { anchor: 'tr', show: 'logo', size: 40 },
    });
    // nothing to sign with: no signature, whatever is ticked
    expect(signing({ signature: true }, { style }).text).toBeNull();
    // no style: the proofs' own defaults, the signature in the bottom right
    const plain = signing({ signature: true, mark: true }, { handle: '@desk', logo: { width: 10, height: 10 } });
    expect([plain.logo.anchor, plain.text.anchor, plain.mark.anchor]).toEqual(['br', 'br', 'tr']);
    expect(signing({}, { style, handle: '@desk' })).toEqual({ logo: null, text: null, mark: null });
  });
});

describe('the credit', () => {
  it('names the ground\'s sources, and the towns\' when the map names one', () => {
    expect(recapCredit({ background: 'map' }, PROVIDERS)).toBe(PROVIDERS[1].attribution);
    expect(recapCredit({}, PROVIDERS, TOWNS.attribution)).toBe(`${PROVIDERS[0].attribution} · Towns © GeoNames (CC BY 4.0)`);
    // a catalogue not read yet still says there is a credit
    expect(recapCredit({}, [])).toBe('Imagery credits');
  });

  it('is always printed, whole, the towns credited only when one is named', async () => {
    expect((await draw()).words).toContain(PROVIDERS[0].attribution);
    expect((await draw({ background: 'map' })).words).toContain(PROVIDERS[1].attribution);
    const named = await draw({}, { towns: TOWNS });
    expect(named.words).toContain('Al Hazm');
    expect(named.words.join(' ')).toContain('© GeoNames (CC BY 4.0)');
    const away = await draw({}, { towns: { ...TOWNS, towns: [{ ...TOWNS.towns[0], lat: 40 }] } });
    expect(away.words.join(' ')).not.toContain('GeoNames');
    // the street map names its own
    expect((await draw({ background: 'map' }, { towns: TOWNS })).words.join(' ')).not.toMatch(/Al Hazm|GeoNames/);
  });

  it('breaks between its parts when it is long, inside the page', () => {
    const measure = (text) => text.length * 9;
    const one = creditLines('Esri, Vantor', measure);
    expect(one.lines).toEqual(['Esri, Vantor']);
    const two = creditLines(`${'a'.repeat(80)} · ${'b'.repeat(60)}`, measure);
    expect(two.lines).toEqual(['a'.repeat(80), 'b'.repeat(60)]);
    for (const { box } of [one, two]) {
      expect(box.x).toBeGreaterThan(0);
      expect(box.x + box.w).toBe(MAP_WIDTH - SIG_MARGIN);
      expect(box.y + box.h).toBeLessThanOrEqual(MAP_HEIGHT);
    }
  });
});

describe('the towns', () => {
  it('are asked of the app\'s own gazetteer for the ground round the places', async () => {
    const get = vi.fn(async () => TOWNS);
    expect(await recapTowns(PLACES, get)).toEqual(TOWNS);
    const url = new URL(get.mock.calls[0][0], 'http://app');
    expect(url.pathname).toBe('/api/geo/towns');
    const [west, south, east, north] = ['west', 'south', 'east', 'north'].map((side) => Number(url.searchParams.get(side)));
    expect(west < 44.1 - 1.9 && east > 44.55 + 1.9 && south < 15.92 - 1.9 && north > 16.21 + 1.9).toBe(true);
    // with the nearest to their middle, and to each place whose country the case does not know
    const near = url.searchParams.getAll('near').map((one) => one.split(',').map(Number));
    expect(near).toHaveLength(3);
    expect(near[0][0]).toBeCloseTo(16.06, 1);
    expect(near.slice(1)).toEqual([[16.21, 44.32], [15.92, 44.55]]);
    expect(await recapTowns([], get)).toEqual({ towns: [], attribution: null });
    expect(get).toHaveBeenCalledTimes(1);
    expect(await recapTowns(PLACES, async () => null)).toEqual({ towns: [], attribution: null });
  });

  it('are looked for the short way round the 180th meridian', () => {
    const box = townsBox(recapPlaces([slide('a', -16.8, 179.9), slide('b', -16.9, -179.9)]));
    expect(box.west).toBeGreaterThan(170);
    expect(box.east).toBeLessThan(-170);
    expect(townsBox(recapPlaces([slide('a', 0, -100), slide('b', 0, 10), slide('c', 0, 130)]))).toMatchObject({ west: -180, east: 180 });
  });
});

describe('the picture', () => {
  it('is drawn offline on a plain ground until tiles are asked for, nothing looked up either', async () => {
    const hasTile = vi.fn();
    const { asked, made, words } = await draw({}, { hasTile });
    expect(asked).toBe(0);
    expect(hasTile).not.toHaveBeenCalled();
    expect(made.flatMap((one) => one.calls).filter((c) => c.op === 'drawImage')).toHaveLength(1);
    // the numbers, their times, the scale's length and the credit: no title, no north
    expect(words.sort()).toEqual(['1', '2', '3', '0:05–0:07 +1', '1:00', '5 km', PROVIDERS[0].attribution].sort());
  });

  it('draws every place\'s dot in one colour', async () => {
    const { page } = await draw();
    const arcs = page.calls.filter((c, i) => c.op === 'arc' && page.calls[i + 1]?.op === 'fill').length;
    expect(arcs).toBe(PLACES.length * 3); // a dark hair, the white ring, the red spot
    const inks = page.calls.filter((c) => c.op === 'fill').map((c) => c.fill);
    expect(inks.filter((one) => one === '#e8352b')).toHaveLength(PLACES.length);
  });

  it('seats the signature a proof\'s margin above the credit, and the mark in its corner', async () => {
    const { page, words, plan } = await draw({ signature: true, mark: true }, { handle: '@desk' });
    expect(words).toContain('@desk');
    const handle = page.calls.find((c) => c.op === 'fillText' && c.args[0] === '@desk');
    const credit = page.calls.find((c) => c.op === 'fillText' && c.args[0] === PROVIDERS[0].attribution);
    expect(handle.args[2] + SIG_TEXT_SIZE * 1.2).toBeLessThan(credit.args[2] - 16);
    const measure = (text) => text.length * 20;
    const boxes = signBoxes(signing({ signature: true, mark: true }, { handle: '@desk' }), { handle: '@desk', measure, foot: 30 });
    expect(boxes.mark.y).toBeLessThan(60);
    for (const label of plan.labels) for (const box of [boxes.handle, boxes.mark]) expect(overlaps(label.box, box)).toBe(false);
  });

  it('draws the line only when asked', async () => {
    const dashed = ({ page }) => page.calls.some((c) => c.op === 'setLineDash' && c.args[0].length);
    expect(dashed(await draw())).toBe(false);
    expect(dashed(await draw({ line: true }))).toBe(true);
  });

  it('has a loupe for places the map cannot tell apart, on tiles no deeper than the imagery', async () => {
    const tight = recapPlaces([slide('a', 16.05, 44.1), slide('b', 16.0506, 44.1006), slide('far', 16.07, 44.13)]);
    const loadTile = vi.fn(async () => ({ close() {} }));
    const hasTile = vi.fn(async (provider, { z }) => z <= 17);
    const { plan, missing } = await draw({}, { loadTile, hasTile }, tight);
    expect(plan.loupes).toHaveLength(1);
    expect(missing).toBe(0);
    expect(hasTile).toHaveBeenCalled();
    const zooms = loadTile.mock.calls.map(([, tile]) => tile.z);
    expect(Math.max(...zooms)).toBe(17);
    expect(new Set(zooms).size).toBeGreaterThan(1);
  });

  it('says how many tiles did not come', async () => {
    const loadTile = vi.fn(async (provider, tile) => (tile.x % 2 ? null : { close() {} }));
    const drawn = await draw({ background: 'map' }, { loadTile, width: PREVIEW_WIDTH, height: PREVIEW_HEIGHT });
    expect(loadTile).toHaveBeenCalledTimes(drawn.asked);
    expect(drawn.missing).toBe(loadTile.mock.calls.filter(([, tile]) => tile.x % 2).length);
  });

  it('puts each scene\'s picture round the map, a place without one keeping its pin', async () => {
    const loadPicture = vi.fn(async (place) => {
      if (place.number === 2) throw new Error('gone');
      return { width: 1280, height: 720, of: place.name };
    });
    const { plan, page } = await draw({ scenes: true }, { loadPicture });
    expect(plan.kind).toBe('scenes');
    expect(plan.pictures.map((one) => one.number).sort()).toEqual([1, 3]);
    expect(plan.labels.map((one) => one.number)).toEqual(['2']);
    expect(page.calls.filter((c) => c.op === 'drawImage' && c.args[0]?.of).map((c) => c.args[0].of).sort()).toEqual(['bridge', 'village']);
    // the map alone reads none
    loadPicture.mockClear();
    expect((await draw({}, { loadPicture })).plan.kind).toBe('map');
    expect(loadPicture).not.toHaveBeenCalled();
  });

  it('says where in the world it is from the outlines the app carries', async () => {
    expect((await draw({}, { world: undefined })).words).toContain('Yemen');
  });

  it('is a 1600 by 900 JPEG under Bluesky\'s picture size, the quality lowered as needed', async () => {
    const { made, makeCanvas } = recorder({ sizes: (q) => (q > 0.8 ? 1_400_000 : 700_000) });
    const { blob } = await buildRecapMap(PLACES, {}, { providers: PROVIDERS, world: null, makeCanvas });
    expect([made.at(-1).width, made.at(-1).height]).toEqual([MAP_WIDTH, MAP_HEIGHT]);
    expect(blob.type).toBe('image/jpeg');
    expect(blob.size).toBeLessThanOrEqual(MAP_MAX_BYTES);
  });

  it('gives a small preview with a URL to show and let go', async () => {
    const { made, makeCanvas } = recorder();
    const shown = await recapMapPreview(PLACES, {}, { world: null, makeCanvas });
    expect([made.at(-1).width, made.at(-1).height]).toEqual([PREVIEW_WIDTH, PREVIEW_HEIGHT]);
    expect(shown.url).toMatch(/^blob:/);
    shown.revoke();
  });
});
