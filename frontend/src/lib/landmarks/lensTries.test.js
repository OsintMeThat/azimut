// The lenses and heights the search tries, as the front says them, pinned to the shared fixture
// tests/fixtures/landmarks_lens_tries.json, which pytest pins engine/landmarks/score.py to.
import { readFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { describe, expect, it } from 'vitest';
import { HEIGHT_TRIES, LENS_TRIES } from './clues.js';

const here = dirname(fileURLToPath(import.meta.url));
const fixture = JSON.parse(readFileSync(join(here, '../../../../tests/fixtures/landmarks_lens_tries.json'), 'utf8'));

describe('what the search tries', () => {
  it('says the lenses and the heights the engine tries', () => {
    expect(LENS_TRIES).toEqual(fixture.lens_tries_deg);
    expect(HEIGHT_TRIES).toEqual(fixture.height_tries_m);
  });
});
