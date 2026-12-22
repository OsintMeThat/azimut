// line.js read on the cases the engine's port (engine/landmarks/lines.py) is held to as well:
// tests/fixtures/landmarks_line_shapes.json. A change to either reading shows here or in pytest.
import { readFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { describe, expect, it } from 'vitest';
import { findJunctions, lineShape } from './line.js';

const here = dirname(fileURLToPath(import.meta.url));
const cases = JSON.parse(readFileSync(join(here, '../../../../../tests/fixtures/landmarks_line_shapes.json'), 'utf8'));

function close(got, want, path = '') {
  if (Array.isArray(want)) {
    expect(got.length, path).toBe(want.length);
    want.forEach((w, k) => close(got[k], w, `${path}[${k}]`));
  } else if (want && typeof want === 'object') {
    expect(Object.keys(got).sort(), path).toEqual(Object.keys(want).sort());
    for (const key of Object.keys(want)) close(got[key], want[key], `${path}.${key}`);
  } else if (typeof want === 'number') {
    expect(Math.abs(got - want), path).toBeLessThan(1e-5);
  } else {
    expect(got, path).toEqual(want);
  }
}

describe('line.js on the cases shared with the engine', () => {
  for (const c of cases.shapes) it(`reads the shape of ${c.name}`, () => close(lineShape(c.points), c.shape));
  for (const c of cases.junctions) it(`meets lines: ${c.name}`, () => close(findJunctions(c.lines).junctions, c.junctions));
});
