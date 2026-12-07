/**
 * The heatmap of a Landmarks search, as the map lays it.
 *
 * The engine sends, for every cell of the grid it searched, how many clues the
 * cell matches (one byte, 255 outside the area, row 0 on the north edge) and
 * the heading it matches them best at (degrees halved, 255 for none). This
 * turns that into a picture laid at the grid's bounds: never a probability,
 * only levels of how many clues a place matches, in Find's ramp (blue to
 * yellow, `HEAT_RAMP`). All of them is the brightest; one and two short
 * follow, every level under that shares one faint look, and under half the
 * clues nothing is drawn, so the imagery stays readable where the search has
 * little to say.
 *
 * A result of the second kind also says, cell by cell, how many clues the map
 * holds against the place (`against`, a byte in the same order, 255 outside).
 * The heat is then laid in tiers, as the places rank: nothing against is
 * strongest, brightest where the most clues are found and fading as fewer are;
 * one against is one faint look; more against is not drawn, nor a place where
 * nothing is found at all. A first-kind result, with no `against`, keeps the
 * levels above.
 *
 * The grid is laid flat about its middle (engine/landmarks/grid.py), so its
 * rows are even in latitude, and the map's are even in Web Mercator. The
 * picture is resampled row by row onto Mercator rows so a cell lands where it
 * stands, a few metres better than laying the grid's rows straight on.
 */
import { HEAT_RAMP } from '../horizon/find.js';

/**
 * The tint of ground where the map is thin (the coverage layer, and its lines in the results): a violet
 * clear of the heat's ramp and of the kinds' colours.
 */
export const THIN_COLOUR = '#b39dff';

/**
 * How strongly a coverage tile is tinted, from the share of the buildings known there that
 * OpenStreetMap holds (`share`): none from 80% up, then three steps as it thins. Steps rather than a
 * ramp, so tiles alike read alike.
 */
export function thinTint(share) {
  const value = Number(share);
  if (share === null || share === undefined || !Number.isFinite(value)) return 0;
  if (value >= 0.8) return 0;
  if (value >= 0.5) return 0.1;
  if (value >= 0.2) return 0.2;
  return 0.3;
}

/** A cell outside the area searched. */
export const OUTSIDE = 255;
/** A cell with no heading. */
export const NO_HEADING = 255;

/**
 * How each level is drawn, from all the clues down: the colour and how opaque
 * (0 to 255). The last look is shared by every level under it, down to the floor.
 */
export const LOOKS = [
  { colour: HEAT_RAMP[4], alpha: 158 },
  { colour: HEAT_RAMP[3], alpha: 120 },
  { colour: HEAT_RAMP[2], alpha: 84 },
  { colour: HEAT_RAMP[1], alpha: 40 },
];

/** Bytes out of base64, or an empty array for nothing. */
export function bytesOf(base64) {
  if (!base64 || typeof base64 !== 'string') return new Uint8Array(0);
  const text = atob(base64);
  const out = new Uint8Array(text.length);
  for (let i = 0; i < text.length; i += 1) out[i] = text.charCodeAt(i);
  return out;
}

/**
 * The heat as numbers, decoded once per result: `{ width, height, bounds, matched, heading, best, against,
 * clearBest }`, `bounds` as `{ south, west, north, east }`, `best` the most clues any cell matches.
 * `against` is the bytes of how many clues the map holds against each cell, or null for a result
 * that sends none (or sends them at the wrong size); `clearBest` the most clues found in a cell with
 * nothing against (0 when no such cell finds any). Null for a heat that does not hold together
 * (sizes that disagree, no bounds).
 */
export function decodeHeat(heat) {
  const grid = heatGrid(heat);
  if (!grid) return null;
  const { width, height, bounds } = grid;
  const matched = bytesOf(heat.matched);
  if (matched.length !== width * height) return null;
  const read = bytesOf(heat.heading);
  const heading = read.length === width * height ? read : new Uint8Array(width * height).fill(NO_HEADING);
  const said = bytesOf(heat.against);
  const against = said.length === width * height ? said : null;
  let best = 0;
  let clearBest = 0;
  for (let i = 0; i < matched.length; i += 1) {
    const value = matched[i];
    if (value === OUTSIDE) continue;
    if (value > best) best = value;
    if (against && against[i] === 0 && value > clearBest) clearBest = value;
  }
  return { width, height, bounds, matched, heading, best, against, clearBest };
}

/** A heat's grid, `{ width, height, bounds }` (`bounds` as `{ south, west, north, east }`), or null when its sizes or bounds do not hold. */
export function heatGrid(heat) {
  const width = Math.trunc(Number(heat?.width));
  const height = Math.trunc(Number(heat?.height));
  const [south, west, north, east] = Array.isArray(heat?.bounds) ? heat.bounds.map(Number) : [];
  if (!(width > 0 && height > 0) || ![south, west, north, east].every(Number.isFinite) || north <= south || east <= west) return null;
  return { width, height, bounds: { south, west, north, east } };
}

/**
 * The fewest clues a drawn cell matches: half of them, rounded up, or the best any cell reaches when
 * that is lower, so the best ground always shows. Never under one.
 */
export function heatFloor(of, best) {
  const half = Math.ceil(Math.max(1, Number(of) || 1) / 2);
  return Math.max(1, Math.min(half, Math.max(1, Number(best) || 0)));
}

/** How a level is drawn, `{ colour, alpha }`, or null under the floor. */
export function levelLook(matched, of, floor) {
  if (!(matched >= floor) || matched < 1) return null;
  const below = Math.max(0, of - matched);
  return LOOKS[Math.min(LOOKS.length - 1, below)];
}

/**
 * How a place is drawn by its tier, `{ colour, alpha }`, or null for one not drawn: with nothing
 * against, `LOOKS[0]` where as many clues are found as any such place (`clearBest`), `LOOKS[1]` one
 * fewer, `LOOKS[2]` fewer still; one against, the faint `LOOKS[3]`; more against, or nothing found,
 * none.
 */
export function tierLook(against, matched, clearBest) {
  if (!(matched >= 1)) return null;
  if (against === 0) return LOOKS[Math.min(2, Math.max(0, (Number(clearBest) || 0) - matched))];
  if (against === 1) return LOOKS[3];
  return null;
}

/** The most clues found at a place with nothing against, read off the result's `levels` (0 for none). */
export function clearBestOf(levels) {
  return Math.max(0, ...(levels ?? []).filter((level) => (level?.against ?? 0) === 0 && level?.places > 0 && Number.isFinite(level?.matched)).map((level) => level.matched));
}

function rgb(hex) {
  const value = Number.parseInt(hex.slice(1), 16);
  return [(value >> 16) & 255, (value >> 8) & 255, value & 255];
}

const mercatorY = (lat) => Math.log(Math.tan(Math.PI / 4 + (lat * Math.PI) / 360));

/**
 * The picture of the heat, `{ width, height, data, floor }`: RGBA bytes, row 0 north, ready for a
 * canvas. The levels under `floor` and the cells outside the area are clear. `mercator` resamples
 * the rows onto Web Mercator's (see the module's note); off, the rows are the grid's own. `top` draws
 * the top tier alone, so the weaker ones never hide the imagery unasked.
 */
export function heatPixels(decoded, of, { mercator = true, top = false } = {}) {
  const { width, height, matched, bounds, best, against, clearBest } = decoded;
  const floor = heatFloor(of, best);
  // the top tier alone, the analyst's default: nothing against and the most found, else the most matched
  const shown = (tier, level) => !top || (against ? tier === 0 && level === clearBest : level === best);
  // each cell's look by a key: its count, and in tiers its count against beside it
  const looks = new Map();
  const keyOf = against ? (i) => (against[i] << 8) | matched[i] : (i) => matched[i];
  if (against) {
    for (const tier of [0, 1]) {
      for (let level = 1; level <= Math.max(of, best); level += 1) {
        const look = tierLook(tier, level, clearBest);
        if (look && shown(tier, level)) looks.set((tier << 8) | level, [...rgb(look.colour), look.alpha]);
      }
    }
  } else {
    for (let level = 1; level <= Math.max(of, best); level += 1) {
      const look = levelLook(level, of, floor);
      if (look && shown(0, level)) looks.set(level, [...rgb(look.colour), look.alpha]);
    }
  }
  const data = paintCells(decoded, (i) => (matched[i] === OUTSIDE ? null : looks.get(keyOf(i))), { mercator });
  return { width, height, data, floor };
}

/** A look as the picture's bytes, `[r, g, b, alpha]`. */
export const lookBytes = (look) => [...rgb(look.colour), look.alpha];

/**
 * The RGBA bytes of a grid laid at its `bounds`, row 0 north, each cell in the look `lookAt(index)`
 * gives it (`[r, g, b, alpha]`, or nothing for clear). `mercator` resamples the rows onto Web
 * Mercator's (see the module's note); off, the rows are the grid's own.
 */
export function paintCells({ width, height, bounds }, lookAt, { mercator = true } = {}) {
  const data = new Uint8ClampedArray(width * height * 4);
  const top = mercatorY(bounds.north);
  const span = top - mercatorY(bounds.south);
  for (let row = 0; row < height; row += 1) {
    let source = row;
    if (mercator && span > 0) {
      // the latitude at this Mercator row's middle, then the grid's row holding it
      const y = top - ((row + 0.5) / height) * span;
      const lat = (2 * Math.atan(Math.exp(y)) - Math.PI / 2) * (180 / Math.PI);
      source = Math.min(height - 1, Math.max(0, Math.floor(((bounds.north - lat) / (bounds.north - bounds.south)) * height)));
    }
    const from = source * width;
    const to = row * width * 4;
    for (let column = 0; column < width; column += 1) {
      const look = lookAt(from + column);
      if (!look) continue;
      const at = to + column * 4;
      data[at] = look[0];
      data[at + 1] = look[1];
      data[at + 2] = look[2];
      data[at + 3] = look[3];
    }
  }
  return data;
}

/**
 * What the heat says at a point, `{ matched, heading, against }` (`heading` null when the cell has none,
 * `against` null for a result that says none), or null outside the grid or the area.
 */
export function heatAt(decoded, { lat, lon }) {
  if (!decoded || !Number.isFinite(lat) || !Number.isFinite(lon)) return null;
  const { width, height, bounds } = decoded;
  if (lat < bounds.south || lat > bounds.north || lon < bounds.west || lon > bounds.east) return null;
  const row = Math.min(height - 1, Math.floor(((bounds.north - lat) / (bounds.north - bounds.south)) * height));
  const column = Math.min(width - 1, Math.floor(((lon - bounds.west) / (bounds.east - bounds.west)) * width));
  const index = row * width + column;
  const matched = decoded.matched[index];
  if (matched === OUTSIDE) return null;
  const halved = decoded.heading[index];
  const against = decoded.against ? decoded.against[index] : null;
  return { matched, heading: halved === NO_HEADING ? null : (halved * 2) % 360, against: against === OUTSIDE ? null : against };
}

/**
 * The legend, one entry per level drawn, most clues first: `{ matched, places, colour, alpha }`, `alpha`
 * from 0 to 1. Read off the result's `levels`, so the counts are the engine's.
 */
export function heatLegend(levels, of, best = null) {
  const list = (levels ?? []).filter((level) => Number.isFinite(level?.matched) && level.matched >= 1);
  const top = best ?? Math.max(0, ...list.map((level) => level.matched));
  const floor = heatFloor(of, top);
  return list
    .map((level) => ({ level, look: levelLook(level.matched, of, floor) }))
    .filter(({ look }) => look)
    .sort((a, b) => b.level.matched - a.level.matched)
    .map(({ level, look }) => ({ matched: level.matched, places: level.places ?? 0, colour: look.colour, alpha: Math.round((look.alpha / 255) * 100) / 100 }));
}

/**
 * A data URL of the picture, through a canvas, or null where none can be had (a test's DOM). `make`
 * hands the canvas, for a caller with its own.
 */
export function heatUrl(pixels, make = () => document.createElement('canvas')) {
  try {
    const canvas = make();
    canvas.width = pixels.width;
    canvas.height = pixels.height;
    const context = canvas.getContext?.('2d');
    if (!context || typeof ImageData === 'undefined') return null;
    context.putImageData(new ImageData(pixels.data, pixels.width, pixels.height), 0, 0);
    return canvas.toDataURL('image/png');
  } catch {
    return null;
  }
}

/** The four corners of a picture laid at `bounds`, as MapLibre's image source takes them. */
export function corners({ south, west, north, east }) {
  return [
    [west, north],
    [east, north],
    [east, south],
    [west, south],
  ];
}

/**
 * The heat on a map: one image source under every shape the tool draws, its pixels read nearest so the
 * cells stay crisp at any zoom. `show` lays a picture (a data URL) at its bounds, or takes it off with
 * null; the layer is made once and its picture swapped, so it never climbs over the shapes laid since.
 */
export function heatLayer(engine, { id = 'landmarks-heat' } = {}) {
  const map = engine?.impl;
  let made = false;

  /** The first layer a surface drew (`lib/map/surface.js` names them `sfc-…`): the heat goes under it. */
  function under() {
    const layers = map.getStyle?.()?.layers ?? [];
    return layers.find((layer) => String(layer.id).startsWith('sfc-'))?.id;
  }

  return {
    show(url, bounds) {
      if (!map) return false;
      if (!url || !bounds) {
        if (made && map.getLayer?.(id)) map.setLayoutProperty(id, 'visibility', 'none');
        return false;
      }
      const coordinates = corners(bounds);
      const source = made ? map.getSource?.(id) : null;
      if (source?.updateImage) {
        source.updateImage({ url, coordinates });
      } else {
        if (map.getLayer?.(id)) map.removeLayer(id);
        if (map.getSource?.(id)) map.removeSource(id);
        map.addSource(id, { type: 'image', url, coordinates });
        map.addLayer(
          { id, type: 'raster', source: id, paint: { 'raster-resampling': 'nearest', 'raster-fade-duration': 0 } },
          under()
        );
        made = true;
      }
      map.setLayoutProperty(id, 'visibility', 'visible');
      return true;
    },
    destroy() {
      if (!map || !made) return;
      // the map may be gone already: a tool's teardown is not ordered against its map's
      try {
        if (map.getLayer?.(id)) map.removeLayer(id);
        if (map.getSource?.(id)) map.removeSource(id);
      } catch {
        /* the map went first */
      }
      made = false;
    },
  };
}
