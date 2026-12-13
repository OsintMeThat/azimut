// @vitest-environment happy-dom
/**
 * A plugin's marks as the maps draw them: checked, kept to a number, the same size at
 * every zoom for a point and a ring, on the ground for a box, and kept out of a capture.
 */
import { afterEach, describe, expect, it, vi } from 'vitest';
import { readdirSync, readFileSync } from 'node:fs';
import { dirname, join, sep } from 'node:path';
import { fileURLToPath } from 'node:url';
import { MAX_MARKS, cleanMark, dropMarksOf, holdPluginMarks, markFor, markShapes, unmarkFor } from './marks.js';

afterEach(() => {
  dropMarksOf('scout');
  dropMarksOf('other');
  document.documentElement.style.removeProperty('--accent');
});

function recorder() {
  const seen = { sets: [], visible: [], destroyed: 0 };
  return {
    seen,
    make: () => ({
      set: (shapes) => seen.sets.push(shapes),
      visible: (on) => seen.visible.push(on),
      destroy: () => (seen.destroyed += 1),
    }),
  };
}

describe('a mark', () => {
  it('keeps what it may say', () => {
    expect(cleanMark({ id: 7, kind: 'ring', lat: 12.6, lon: 43.3, label: '  Quay  ', colour: 'red' })).toEqual({
      id: '7', kind: 'ring', lat: 12.6, lon: 43.3, label: 'Quay',
    });
    expect(cleanMark({ id: 'zone', kind: 'box', bbox: [12.5, 43.2, 12.7, 43.4] })).toEqual({
      id: 'zone', kind: 'box', bbox: [12.5, 43.2, 12.7, 43.4], label: '',
    });
    expect(cleanMark({ id: 'x'.repeat(81), kind: 'point', lat: 1, lon: 2 })).toBeNull();
    expect(cleanMark({ id: ' ', kind: 'point', lat: 1, lon: 2 })).toBeNull();
    expect(cleanMark({ id: 'x', kind: 'point', lat: 1, lon: 200 })).toBeNull();
    expect(cleanMark({ id: 'x', kind: 'box', bbox: [1, 5, 2, 4] })).toBeNull();
    expect(cleanMark({ id: 'x', kind: 'point', lat: 1, lon: 2, label: 'y'.repeat(200) }).label).toHaveLength(80);
  });

  it('is a page element the size of a button for a point and a ring, its word escaped', () => {
    markFor('scout', { id: 'a', kind: 'point', lat: 1, lon: 2, label: '<b>Quay</b>' });
    markFor('scout', { id: 'b', kind: 'ring', lat: 3, lon: 4 });
    const [point, ring] = markShapes();
    expect(point).toMatchObject({ kind: 'marker', id: 'scout:a', at: { lat: 1, lon: 2 }, size: [14, 14], className: 'plugin-mark plugin-mark-point' });
    expect(point.html).toBe('<span class="plugin-mark-label">&#60;b&#62;Quay&#60;/b&#62;</span>');
    expect(ring).toMatchObject({ kind: 'marker', size: [34, 34], className: 'plugin-mark plugin-mark-ring', html: '' });
  });

  it('is drawn on the ground for a box, in the theme\'s accent, its word on its corner', () => {
    document.documentElement.style.setProperty('--accent', '#5dc9b3');
    markFor('scout', { id: 'z', kind: 'box', bbox: [10, 20, 11, 21], label: 'Search here' });
    const [box, corner] = markShapes();
    expect(box).toEqual({
      kind: 'rect', id: 'scout:z', bounds: { south: 10, west: 20, north: 11, east: 21 },
      style: { stroke: '#5dc9b3', strokeWidth: 2, fill: '#5dc9b3', fillOpacity: 0.08, interactive: false },
    });
    expect(corner).toMatchObject({ kind: 'marker', id: 'scout:z:label', at: { lat: 11, lon: 20 }, className: 'plugin-mark plugin-mark-corner' });
  });
});

describe('a plugin\'s marks', () => {
  it('are kept to a number, a mark moved under its id never counting twice', () => {
    for (let n = 0; n < MAX_MARKS; n += 1) expect(markFor('scout', { id: n, kind: 'point', lat: 0, lon: n / 10 })).toBe(true);
    expect(markFor('scout', { id: 'one more', kind: 'point', lat: 0, lon: 0 })).toBe(false);
    expect(markFor('scout', { id: 3, kind: 'ring', lat: 1, lon: 1 })).toBe(true);
    // another plugin has its own allowance
    expect(markFor('other', { id: 'a', kind: 'point', lat: 0, lon: 0 })).toBe(true);
    expect(markShapes()).toHaveLength(MAX_MARKS + 1);
  });

  it('come off one at a time or all together', () => {
    markFor('scout', { id: 'a', kind: 'point', lat: 0, lon: 0 });
    markFor('scout', { id: 'b', kind: 'point', lat: 0, lon: 1 });
    expect(unmarkFor('scout', 'a')).toBe(true);
    expect(unmarkFor('scout', 'a')).toBe(false);
    expect(unmarkFor('scout')).toBe(true);
    expect(unmarkFor('scout')).toBe(false);
    expect(markShapes()).toEqual([]);
  });
});

describe('a map holding them', () => {
  it('lays no layer before a mark comes, draws what there is, and lets go with its map', () => {
    const map = recorder();
    let made = 0;
    const held = holdPluginMarks({}, { make: (engine) => (made += 1, map.make(engine)) });
    expect(map.seen.sets).toEqual([]);
    expect(made).toBe(0);
    markFor('scout', { id: 'a', kind: 'point', lat: 0, lon: 0 });
    unmarkFor('scout');
    expect(map.seen.sets.map((shapes) => shapes.length)).toEqual([1, 0]);
    held.release();
    held.release();
    expect(map.seen.destroyed).toBe(1);
    // gone: a mark laid now no longer reaches it
    markFor('scout', { id: 'b', kind: 'point', lat: 0, lon: 0 });
    expect(map.seen.sets).toHaveLength(2);
  });

  it('hides them while the map is grabbed for a capture, a mark laid meanwhile too', () => {
    const map = recorder();
    const held = holdPluginMarks({}, { make: map.make });
    held.visible(false);
    markFor('scout', { id: 'a', kind: 'point', lat: 0, lon: 0 });
    held.visible(true);
    expect(map.seen.visible).toEqual([false, true]);
    held.release();
  });
});

describe('a picture of the map', () => {
  it('is taken without them, overlapping ones too, and they come back after', async () => {
    const map = recorder();
    const held = holdPluginMarks({}, { make: map.make });
    markFor('scout', { id: 'a', kind: 'box', bbox: [10, 20, 11, 21] });
    const during = [];
    const ends = [];
    const source = {
      name: 'map',
      snapshot(options) {
        during.push([this.name, options, map.seen.visible.at(-1)]);
        return new Promise((resolve) => ends.push(resolve));
      },
    };
    held.leftOut(source);
    const first = source.snapshot({ laid: true });
    const second = source.snapshot();
    await vi.waitFor(() => expect(ends).toHaveLength(2));
    expect(during).toEqual([['map', { laid: true }, false], ['map', undefined, false]]);
    ends[0]('one');
    expect(await first).toBe('one');
    expect(map.seen.visible).toEqual([false]); // the second is still being taken
    ends[1]('two');
    expect(await second).toBe('two');
    expect(map.seen.visible).toEqual([false, true]);
    held.release();
  });

  it('is taken as before on a map that never held one', () => {
    const map = recorder();
    const held = holdPluginMarks({}, { make: map.make });
    const snapshot = async () => 'one';
    const source = { snapshot };
    held.leftOut(source);
    expect(source.snapshot).toBe(snapshot);
    markFor('scout', { id: 'a', kind: 'point', lat: 0, lon: 0 });
    expect(source.snapshot).not.toBe(snapshot);
    held.release();
  });

  it('that fails brings them back, unless the map is being grabbed', async () => {
    const map = recorder();
    const held = holdPluginMarks({}, { make: map.make });
    markFor('scout', { id: 'a', kind: 'point', lat: 0, lon: 0 });
    const source = { snapshot: async () => Promise.reject(new Error('lost')) };
    held.leftOut(source);
    await expect(source.snapshot()).rejects.toThrow('lost');
    expect(map.seen.visible).toEqual([false, true]);
    held.visible(false);
    await expect(source.snapshot()).rejects.toThrow('lost');
    expect(map.seen.visible).toEqual([false, true, false]);
    held.release();
  });

  it('is taken this way from the flat map and from the globe', () => {
    const src = join(dirname(fileURLToPath(import.meta.url)), '..', '..');
    const surface = readFileSync(join(src, 'tools', 'satellite', 'MapSurface.svelte'), 'utf8');
    expect(surface).toContain('marks?.leftOut(flat)');
    expect(surface).toContain('marks?.leftOut(globe)');
  });
});

describe('the maps that hold them', () => {
  it('are every map tab\'s, and no dialog\'s or side map\'s', () => {
    // a path, not a URL: happy-dom's URL is not the one node:fs takes
    const src = join(dirname(fileURLToPath(import.meta.url)), '..', '..');
    const holding = {};
    for (const file of readdirSync(src, { recursive: true })) {
      if (!String(file).endsWith('.svelte')) continue;
      const source = readFileSync(join(src, String(file)), 'utf8');
      const marked = source.match(/<MapSurface\s+pluginMarks\b/g)?.length ?? 0;
      if (!marked) continue;
      // a map tab marks each of its maps, Compare's two included
      expect(marked, String(file)).toBe(source.match(/<MapSurface\b/g).length);
      holding[String(file).split(sep).join('/')] = marked;
    }
    expect(holding).toEqual({
      'tools/Compare.svelte': 2,
      'tools/Detect.svelte': 1,
      'tools/Horizon.svelte': 1,
      'tools/Satellite.svelte': 1,
      'tools/landmarks/LandmarksMap.svelte': 1,
    });
  });
});
