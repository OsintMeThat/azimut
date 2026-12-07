import { describe, expect, it, vi } from 'vitest';
import { HEAT_RAMP } from '../horizon/find.js';
import {
  LOOKS,
  NO_HEADING,
  OUTSIDE,
  bytesOf,
  clearBestOf,
  corners,
  decodeHeat,
  heatAt,
  heatFloor,
  heatLayer,
  heatLegend,
  heatPixels,
  heatUrl,
  levelLook,
  tierLook,
} from './heat.js';

const b64 = (bytes) => btoa(String.fromCharCode(...bytes));

/** A heat of `rows` (arrays of matched counts, row 0 north) over a small box, `against` beside them for the second kind. */
function heatOf(rows, headings = null, bounds = [45, 6, 45.01, 6.02], against = null) {
  const width = rows[0].length;
  return {
    bounds,
    width,
    height: rows.length,
    matched: b64(rows.flat()),
    heading: headings ? b64(headings.flat()) : undefined,
    ...(against ? { against: b64(against.flat()) } : {}),
  };
}

const rgb = (hex) => [1, 3, 5].map((i) => Number.parseInt(hex.slice(i, i + 2), 16));

describe('decoding the heat', () => {
  it('reads base64 into bytes, and nothing into none', () => {
    expect([...bytesOf(b64([0, 5, 255]))]).toEqual([0, 5, 255]);
    expect(bytesOf('').length).toBe(0);
    expect(bytesOf(null).length).toBe(0);
  });

  it('holds the sizes, the bounds and the best count, outside cells left out of the best', () => {
    const decoded = decodeHeat(heatOf([[1, 2, OUTSIDE], [3, 0, 2]]));
    expect(decoded).toMatchObject({ width: 3, height: 2, best: 3, bounds: { south: 45, west: 6, north: 45.01, east: 6.02 } });
    // no heading sent: every cell has none
    expect([...decoded.heading]).toEqual(new Array(6).fill(NO_HEADING));
  });

  it('refuses a heat whose sizes or bounds do not hold together', () => {
    expect(decodeHeat(null)).toBeNull();
    expect(decodeHeat({ ...heatOf([[1, 2]]), width: 3 })).toBeNull();
    expect(decodeHeat({ ...heatOf([[1, 2]]), bounds: [45, 6, 44, 7] })).toBeNull();
    expect(decodeHeat({ ...heatOf([[1, 2]]), bounds: [45, 6] })).toBeNull();
  });
});

describe('the levels drawn', () => {
  it('draws from half the clues up, or from the best when no cell gets that far', () => {
    expect(heatFloor(5, 5)).toBe(3);
    expect(heatFloor(8, 8)).toBe(4);
    expect(heatFloor(2, 2)).toBe(1);
    expect(heatFloor(1, 1)).toBe(1);
    // the best ground always shows
    expect(heatFloor(8, 2)).toBe(2);
    expect(heatFloor(5, 0)).toBe(1);
  });

  it('gives all the clues the brightest look, then one and two short, and one faint look below', () => {
    expect(levelLook(5, 5, 1)).toBe(LOOKS[0]);
    expect(levelLook(4, 5, 1)).toBe(LOOKS[1]);
    expect(levelLook(3, 5, 1)).toBe(LOOKS[2]);
    expect(levelLook(2, 5, 1)).toBe(LOOKS[3]);
    expect(levelLook(1, 5, 1)).toBe(LOOKS[3]);
    expect(levelLook(2, 5, 3)).toBeNull();
    expect(levelLook(0, 5, 0)).toBeNull();
    // in Find's ramp, brightest at the top, fading as it goes down
    expect(LOOKS.map((look) => look.colour)).toEqual([HEAT_RAMP[4], HEAT_RAMP[3], HEAT_RAMP[2], HEAT_RAMP[1]]);
    for (let i = 1; i < LOOKS.length; i += 1) expect(LOOKS[i].alpha).toBeLessThan(LOOKS[i - 1].alpha);
  });
});

describe('the picture', () => {
  it('paints each level in its look, leaves the area outside and the levels under the floor clear', () => {
    const decoded = decodeHeat(heatOf([[5, 4, 3, 2, 0, OUTSIDE]]));
    const { data, floor, width, height } = heatPixels(decoded, 5, { mercator: false });
    expect([width, height, floor]).toEqual([6, 1, 3]);
    const pixel = (i) => [...data.slice(i * 4, i * 4 + 4)];
    expect(pixel(0)).toEqual([...rgb(LOOKS[0].colour), LOOKS[0].alpha]);
    expect(pixel(1)).toEqual([...rgb(LOOKS[1].colour), LOOKS[1].alpha]);
    expect(pixel(2)).toEqual([...rgb(LOOKS[2].colour), LOOKS[2].alpha]);
    expect(pixel(3)).toEqual([0, 0, 0, 0]);
    expect(pixel(4)).toEqual([0, 0, 0, 0]);
    expect(pixel(5)).toEqual([0, 0, 0, 0]);
  });

  it('keeps row 0 on the north edge', () => {
    const decoded = decodeHeat(heatOf([[2], [0]]));
    const { data } = heatPixels(decoded, 2, { mercator: false });
    expect(data[3]).toBe(LOOKS[0].alpha);
    expect(data[7]).toBe(0);
  });

  it('lays the rows on Mercator ones: a small box keeps every row, a tall one stretches its north', () => {
    // a few hundred metres: Mercator and the grid agree row for row
    const rows = Array.from({ length: 8 }, (_, r) => [r % 2 ? 2 : 0]);
    const small = heatPixels(decodeHeat(heatOf(rows, null, [45, 6, 45.005, 6.01])), 2);
    expect([...small.data].filter((_, i) => i % 4 === 3)).toEqual(rows.map(([v]) => (v ? LOOKS[0].alpha : 0)));
    // ten degrees tall at 60° north: Mercator stretches the north, so the grid's north half takes more rows
    const tall = Array.from({ length: 100 }, (_, r) => [r < 50 ? 2 : 1]);
    const { data } = heatPixels(decodeHeat(heatOf(tall, null, [55, 6, 65, 7])), 2);
    const north = [...data].filter((_, i) => i % 4 === 3).filter((alpha) => alpha === LOOKS[0].alpha).length;
    expect(north).toBeGreaterThan(50);
  });
});

describe('reading a point', () => {
  it('says how many clues the cell under a point matches and its heading, nothing outside', () => {
    const decoded = decodeHeat(heatOf([[5, 4], [OUTSIDE, 3]], [[106, NO_HEADING], [0, 45]], [45, 6, 45.02, 6.02]));
    expect(heatAt(decoded, { lat: 45.015, lon: 6.005 })).toEqual({ matched: 5, heading: 212, against: null });
    expect(heatAt(decoded, { lat: 45.015, lon: 6.015 })).toEqual({ matched: 4, heading: null, against: null });
    expect(heatAt(decoded, { lat: 45.005, lon: 6.005 })).toBeNull();
    expect(heatAt(decoded, { lat: 45.005, lon: 6.015 })).toEqual({ matched: 3, heading: 90, against: null });
    expect(heatAt(decoded, { lat: 46, lon: 6.01 })).toBeNull();
    expect(heatAt(null, { lat: 45, lon: 6 })).toBeNull();
  });
});

describe('the tiers of a result that says what is against each place', () => {
  it('decodes what is against each cell, and the most found where nothing is', () => {
    const decoded = decodeHeat(heatOf([[3, 5, OUTSIDE], [2, 4, 1]], null, undefined, [[0, 1, OUTSIDE], [0, 2, 0]]));
    expect([...decoded.against]).toEqual([0, 1, OUTSIDE, 0, 2, 0]);
    expect(decoded.best).toBe(5);
    // the 5 and the 4 have something against them: the best clear cell finds 3
    expect(decoded.clearBest).toBe(3);
  });

  it('reads a first-kind heat, or an against of the wrong size, as saying nothing against', () => {
    expect(decodeHeat(heatOf([[1, 2]])).against).toBeNull();
    expect(decodeHeat({ ...heatOf([[1, 2]]), against: b64([0]) }).against).toBeNull();
    expect(decodeHeat(heatOf([[1, 2]])).clearBest).toBe(0);
  });

  it('draws nothing against strongest by what is found, one against faint, more against and nothing found not at all', () => {
    expect(tierLook(0, 5, 5)).toBe(LOOKS[0]);
    expect(tierLook(0, 4, 5)).toBe(LOOKS[1]);
    expect(tierLook(0, 3, 5)).toBe(LOOKS[2]);
    expect(tierLook(0, 1, 5)).toBe(LOOKS[2]);
    expect(tierLook(1, 5, 5)).toBe(LOOKS[3]);
    expect(tierLook(1, 1, 5)).toBe(LOOKS[3]);
    expect(tierLook(2, 5, 5)).toBeNull();
    expect(tierLook(0, 0, 5)).toBeNull();
    expect(tierLook(1, 0, 5)).toBeNull();
    // the best clear place is the brightest, however few it finds
    expect(tierLook(0, 2, 2)).toBe(LOOKS[0]);
  });

  it('paints each cell in its tier', () => {
    const decoded = decodeHeat(heatOf([[3, 2, 1, 5, 4, 0, 3]], null, undefined, [[0, 0, 0, 1, 2, 0, OUTSIDE]]));
    const { data } = heatPixels(decoded, 5, { mercator: false });
    const pixel = (i) => [...data.slice(i * 4, i * 4 + 4)];
    expect(pixel(0)).toEqual([...rgb(LOOKS[0].colour), LOOKS[0].alpha]);
    expect(pixel(1)).toEqual([...rgb(LOOKS[1].colour), LOOKS[1].alpha]);
    expect(pixel(2)).toEqual([...rgb(LOOKS[2].colour), LOOKS[2].alpha]);
    // five found with one against: fainter than one found with nothing against
    expect(pixel(3)).toEqual([...rgb(LOOKS[3].colour), LOOKS[3].alpha]);
    expect(pixel(4)).toEqual([0, 0, 0, 0]);
    expect(pixel(5)).toEqual([0, 0, 0, 0]);
    // against says the cell lies outside: clear
    expect(pixel(6)).toEqual([0, 0, 0, 0]);
  });

  it('paints the top tier alone when asked: nothing against and the most found, the rest left to the imagery', () => {
    const decoded = decodeHeat(heatOf([[3, 2, 1, 5, 4, 0, 3]], null, undefined, [[0, 0, 0, 1, 2, 0, OUTSIDE]]));
    const { data } = heatPixels(decoded, 5, { mercator: false, top: true });
    const alpha = [...data].filter((_, i) => i % 4 === 3);
    expect(alpha).toEqual([LOOKS[0].alpha, 0, 0, 0, 0, 0, 0]);
    // a first-kind heat: the most matched alone
    const first = heatPixels(decodeHeat(heatOf([[5, 4, 3, 5]])), 5, { mercator: false, top: true });
    expect([...first.data].filter((_, i) => i % 4 === 3)).toEqual([LOOKS[0].alpha, 0, 0, LOOKS[0].alpha]);
  });

  it('says what is against the cell under a point', () => {
    const decoded = decodeHeat(heatOf([[4, 2]], [[106, 0]], [45, 6, 45.01, 6.02], [[0, 3]]));
    expect(heatAt(decoded, { lat: 45.005, lon: 6.005 })).toEqual({ matched: 4, heading: 212, against: 0 });
    expect(heatAt(decoded, { lat: 45.005, lon: 6.015 })).toEqual({ matched: 2, heading: 0, against: 3 });
  });

  it('reads the most found with nothing against off the levels', () => {
    expect(clearBestOf([{ against: 0, matched: 3, places: 12 }, { against: 0, matched: 5, places: 0 }, { against: 1, matched: 5, places: 40 }])).toBe(3);
    expect(clearBestOf([{ against: 1, matched: 4, places: 2 }])).toBe(0);
    // a first-kind level says nothing against
    expect(clearBestOf([{ matched: 4, places: 2 }])).toBe(4);
    expect(clearBestOf(null)).toBe(0);
  });
});

describe('the legend', () => {
  it('lists the levels drawn, most clues first, with their counts and looks', () => {
    const legend = heatLegend([{ matched: 4, places: 340 }, { matched: 5, places: 12 }, { matched: 2, places: 9000 }, { matched: 3, places: 2100 }], 5);
    expect(legend.map((entry) => [entry.matched, entry.places])).toEqual([[5, 12], [4, 340], [3, 2100]]);
    expect(legend[0]).toMatchObject({ colour: LOOKS[0].colour, alpha: Math.round((LOOKS[0].alpha / 255) * 100) / 100 });
  });

  it('starts at the best level reached', () => {
    const legend = heatLegend([{ matched: 2, places: 40 }, { matched: 1, places: 900 }], 8);
    expect(legend.map((entry) => entry.matched)).toEqual([2]);
  });
});

describe('on the map', () => {
  it('has the corners MapLibre wants, north-west first and clockwise', () => {
    expect(corners({ south: 1, west: 2, north: 3, east: 4 })).toEqual([[2, 3], [4, 3], [4, 1], [2, 1]]);
  });

  it('makes a data URL through a canvas, and none where no canvas draws', () => {
    const putImageData = vi.fn();
    const canvas = { getContext: () => ({ putImageData }), toDataURL: () => 'data:image/png;base64,AAA' };
    globalThis.ImageData ??= class {
      constructor(data, width, height) {
        Object.assign(this, { data, width, height });
      }
    };
    expect(heatUrl({ width: 1, height: 1, data: new Uint8ClampedArray(4) }, () => canvas)).toBe('data:image/png;base64,AAA');
    expect(putImageData).toHaveBeenCalledTimes(1);
    expect(heatUrl({ width: 1, height: 1, data: new Uint8ClampedArray(4) }, () => ({ getContext: () => null }))).toBeNull();
  });

  /** A MapLibre map, as far as the layer reads it. */
  function fakeMap(layers = []) {
    const sources = {};
    const order = [...layers];
    return {
      sources,
      order,
      layout: {},
      getStyle: () => ({ layers: order.map((id) => ({ id })) }),
      getLayer: (id) => (order.includes(id) ? { id } : undefined),
      getSource: (id) => sources[id],
      addSource: vi.fn((id, spec) => {
        sources[id] = { ...spec, updateImage: vi.fn() };
      }),
      addLayer: vi.fn((spec, before) => {
        const at = before ? order.indexOf(before) : -1;
        if (at < 0) order.push(spec.id);
        else order.splice(at, 0, spec.id);
      }),
      removeLayer: vi.fn((id) => order.splice(order.indexOf(id), 1)),
      removeSource: vi.fn((id) => delete sources[id]),
      setLayoutProperty: vi.fn(function (id, key, value) {
        this.layout[`${id}.${key}`] = value;
      }),
    };
  }

  it('lays the picture under the shapes the tool drew, read nearest, and swaps it rather than adding another', () => {
    const map = fakeMap(['base', 'sfc-1-fill', 'sfc-1-line']);
    const layer = heatLayer({ impl: map });
    const bounds = { south: 1, west: 2, north: 3, east: 4 };
    expect(layer.show('data:a', bounds)).toBe(true);
    expect(map.order).toEqual(['base', 'landmarks-heat', 'sfc-1-fill', 'sfc-1-line']);
    expect(map.sources['landmarks-heat']).toMatchObject({ type: 'image', url: 'data:a', coordinates: corners(bounds) });
    expect(map.addLayer.mock.calls[0][0].paint['raster-resampling']).toBe('nearest');
    layer.show('data:b', bounds);
    expect(map.addSource).toHaveBeenCalledTimes(1);
    expect(map.sources['landmarks-heat'].updateImage).toHaveBeenCalledWith({ url: 'data:b', coordinates: corners(bounds) });
  });

  it('hides the picture for none, and takes everything away on destroy', () => {
    const map = fakeMap();
    const layer = heatLayer({ impl: map });
    layer.show('data:a', { south: 1, west: 2, north: 3, east: 4 });
    expect(layer.show(null, null)).toBe(false);
    expect(map.layout['landmarks-heat.visibility']).toBe('none');
    layer.destroy();
    expect(map.order).toEqual([]);
    expect(map.sources['landmarks-heat']).toBeUndefined();
  });

  it('does nothing on a map that is not there', () => {
    const layer = heatLayer(null);
    expect(layer.show('data:a', { south: 1, west: 2, north: 3, east: 4 })).toBe(false);
    expect(() => layer.destroy()).not.toThrow();
  });
});
