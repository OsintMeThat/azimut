/**
 * The sheet's scale: a plan drawn from memory lies on squares of metres, the same size everywhere, so what
 * is drawn beside them can be judged. `scale` is pixels a metre.
 *
 * The sheet's frame is the engine's: the camera at (0, 0), +y the way the photo faces, +x right, metres. On
 * screen +y is down.
 */
import { bearingText, roughDistance } from './clues.js';
import { bearingOfPoint, centroidOf } from './draw.js';
import { formatDistance } from '../measure.js';
import { nearestOnPath } from './sketch/plane.js';

/** A point of the sheet (metres) as an offset from the camera on screen (pixels). */
export const toOffset = ([x, y], scale) => ({ x: x * scale, y: -y * scale || 0 });

/** An offset from the camera on screen back to a point of the sheet, metres. */
export const fromOffset = ({ x, y }, scale) => [x / scale, -y / scale || 0];

/** The least a square is wide on screen, pixels. */
export const SQUARE_PX = 26;

/** The metres a square spans at a scale: 1, 2 or 5 times a power of ten, the finest that is `SQUARE_PX` wide. */
export function sheetStep(scale) {
  const least = SQUARE_PX / Math.max(1e-9, scale);
  const power = 10 ** Math.floor(Math.log10(least));
  return [1, 2, 5, 10].map((lead) => lead * power).find((step) => step >= least * (1 - 1e-9));
}

/**
 * The lines of the squares across a field, counted from the camera: `x` those running up, `y` those running
 * across, each `{ metres, at, strong }`, `at` its pixel, every fifth one strong.
 */
export function sheetLines({ step, scale, eye, width, height }) {
  const along = (from, to, sign) => {
    const out = [];
    for (let n = Math.ceil(from / step); n <= to / step; n += 1) {
      const metres = n * step || 0;
      out.push({ metres, at: (sign > 0 ? eye.x : eye.y) + sign * metres * scale, strong: n % 5 === 0 });
    }
    return out;
  };
  return {
    x: along(-eye.x / scale, (width - eye.x) / scale, 1),
    y: along(-(height - eye.y) / scale, eye.y / scale, -1),
  };
}

/** A round distance as the sheet labels it: "50 m", "1.5 km", in the analyst's units. */
export function metresText(metres, units = 'metric') {
  if (units !== 'metric') return formatDistance(metres, units);
  return metres < 1000 ? `${+metres.toFixed(1)} m` : `${+(metres / 1000).toFixed(2)} km`;
}

/** Where along a line its number goes: a third of its length, clear of its ends and of the handle in its middle. */
export function numberAt(points) {
  const lengths = points.slice(1).map(([x, y], i) => Math.hypot(x - points[i][0], y - points[i][1]));
  let left = lengths.reduce((sum, one) => sum + one, 0) / 3;
  for (const [i, length] of lengths.entries()) {
    if (length > 0 && left <= length) return points[i].map((v, axis) => v + ((points[i + 1][axis] - v) * left) / length);
    left -= length;
  }
  return points[0];
}

/** Where a thing drawn stands, as its card says it: "≈ 40 m, 12° left", "under you". */
export function placeText(points, units = 'metric') {
  if (!points?.length) return '';
  if (points.length > 1 && nearestOnPath([0, 0], points).distance < 4) return 'passes under you';
  const middle = centroidOf(points);
  const metres = Math.hypot(...middle);
  if (metres < 1) return 'under you';
  const way = bearingOfPoint(middle);
  return `${roughDistance(metres, units)}, ${Math.abs(way) > 160 ? 'behind' : bearingText(way)}`;
}
