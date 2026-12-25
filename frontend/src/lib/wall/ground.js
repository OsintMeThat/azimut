/**
 * The ground under a wall: quiet contour lines, the same ones every time.
 *
 * Worked out on a coarse grid (marching squares over a few octaves of value noise), so it takes
 * a few milliseconds once and nothing while the wall moves over it.
 */
const STEP = 14;
const LEVELS = 30;

function hash(x, y) {
  let n = (x * 374761393 + y * 668265263) | 0;
  n = Math.imul(n ^ (n >>> 13), 1274126177);
  return ((n ^ (n >>> 16)) >>> 0) / 4294967295;
}
const ease = (t) => t * t * t * (t * (t * 6 - 15) + 10);
function noise(x, y) {
  const [i, j] = [Math.floor(x), Math.floor(y)];
  const [u, v] = [ease(x - i), ease(y - j)];
  const top = hash(i, j) + (hash(i + 1, j) - hash(i, j)) * u;
  const low = hash(i, j + 1) + (hash(i + 1, j + 1) - hash(i, j + 1)) * u;
  return top + (low - top) * v;
}
const heightAt = (x, y) => noise(x / 340, y / 340) * 0.6 + noise(x / 170 + 40, y / 170 + 40) * 0.27 + noise(x / 85 + 90, y / 85 + 90) * 0.13;

/** The contour lines of a sheet that size: `[{ strong, segments: [x1, y1, x2, y2, …] }]`. */
export function contours(width, height) {
  const cols = Math.ceil(width / STEP) + 1;
  const rows = Math.ceil(height / STEP) + 1;
  const field = new Float32Array(cols * rows);
  for (let j = 0; j < rows; j += 1) for (let i = 0; i < cols; i += 1) field[j * cols + i] = heightAt(i * STEP, j * STEP) * LEVELS;
  const lines = new Map();
  for (let j = 0; j < rows - 1; j += 1) {
    for (let i = 0; i < cols - 1; i += 1) {
      const [a, b, c, d] = [field[j * cols + i], field[j * cols + i + 1], field[(j + 1) * cols + i + 1], field[(j + 1) * cols + i]];
      const [x, y] = [i * STEP, j * STEP];
      for (let level = Math.ceil(Math.min(a, b, c, d)); level <= Math.max(a, b, c, d); level += 1) {
        const cuts = [];
        const cut = (from, to, x1, y1, x2, y2) => {
          if (from < level === to < level) return;
          const share = (level - from) / (to - from);
          cuts.push(x1 + (x2 - x1) * share, y1 + (y2 - y1) * share);
        };
        cut(a, b, x, y, x + STEP, y);
        cut(b, c, x + STEP, y, x + STEP, y + STEP);
        cut(c, d, x + STEP, y + STEP, x, y + STEP);
        cut(d, a, x, y + STEP, x, y);
        if (!lines.has(level)) lines.set(level, []);
        for (let k = 0; k + 3 < cuts.length; k += 4) lines.get(level).push(cuts[k], cuts[k + 1], cuts[k + 2], cuts[k + 3]);
      }
    }
  }
  return [...lines].map(([level, segments]) => ({ strong: level % 5 === 0, segments }));
}
