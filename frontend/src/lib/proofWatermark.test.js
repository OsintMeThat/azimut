import { describe, expect, it } from 'vitest';
import { readFileSync } from 'node:fs';
import { FakeKonva } from './konva.fixture.js';
import { applyProofStyle, normalizeProofStyle, templateFromProof, toSpec } from './composer.js';
import { drawPage } from './proofPage.js';
import { sampleProof } from './proofSample.js';
import {
  TILE_MAX, WATERMARK_HELP, WATERMARK_MAX, newWatermark, normalizeWatermark, normalizeWatermarks,
  tileCenters, watermarkName, watermarkNodes, watermarkPlace,
} from './proofWatermark.js';

const list = readFileSync(new URL('../components/WatermarkList.svelte', import.meta.url), 'utf8');

describe('a watermark as stored', () => {
  it('starts as faint words repeated across the page, turned, with an id of its own', () => {
    const one = newWatermark({ text: '@desk' });
    expect(one).toMatchObject({ kind: 'text', text: '@desk', tile: true, opacity: 0.25, angle: -30, x: 0.5, y: 0.5 });
    expect(newWatermark().id).not.toBe(newWatermark().id);
    expect(newWatermark({ kind: 'logo' }).kind).toBe('logo');
  });

  it('reads what it can and bounds the rest', () => {
    const read = normalizeWatermark({
      id: 'w1', kind: 'stamp', text: 'x'.repeat(200), color: 'red', opacity: 9, size: -4, angle: 400,
      tile: 'no', spacing: Number.NaN, x: 3, y: -1,
    });
    expect(read).toEqual({
      id: 'w1', kind: 'text', text: 'x'.repeat(80), color: '#ffffff', opacity: 1, size: 10, angle: 90,
      tile: true, spacing: 2, x: 1, y: 0,
    });
    expect(normalizeWatermark(null)).toBeNull();
    expect(normalizeWatermark([])).toBeNull();
    expect(normalizeWatermark({ color: '#ABCDEF' }).color).toBe('#abcdef');
  });

  it('keeps a list of real ones, as many as allowed, each id its own and the same on every read', () => {
    expect(normalizeWatermarks('many')).toEqual([]);
    const read = normalizeWatermarks([{ id: 'a' }, null, { id: 'a' }, { id: '../x' }, { text: 'b' }]);
    expect(read.map((one) => one.id)).toEqual(['a', 'w2', 'w3', 'w4']);
    expect(normalizeWatermarks(read)).toEqual(read);
    expect(normalizeWatermarks(Array.from({ length: 80 }, () => ({})))).toHaveLength(WATERMARK_MAX);
  });

  it('is named in its row by its words, or as the logo', () => {
    expect(watermarkName({ kind: 'text', text: ' DRAFT ' })).toBe('DRAFT');
    expect(watermarkName({ kind: 'text', text: '' })).toBe('No words yet');
    expect(watermarkName({ kind: 'logo', text: 'ignored' })).toBe('Logo');
  });
});

describe('a proof and its watermarks', () => {
  const marks = [{ ...newWatermark({ text: '@desk' }), id: 'w1' }];

  it('saves them only when there are some, so a proof without any saves as it did', () => {
    const plain = toSpec({ title: 'T', panels: [], shapes: [] });
    expect(plain).not.toHaveProperty('watermarks');
    expect(toSpec({ title: 'T', panels: [], shapes: [], watermarks: [] })).toEqual(plain);
    expect(toSpec({ title: 'T', panels: [], shapes: [], watermarks: marks }).watermarks).toEqual(marks);
  });

  it('carries them through a template and a new slide, as part of the look', () => {
    const style = templateFromProof({ panels: [], shapes: [], watermarks: marks });
    expect(style.watermarks).toEqual(marks);
    const target = { panels: [], shapes: [], watermarks: [] };
    applyProofStyle(target, style);
    expect(target.watermarks).toEqual(marks);
  });

  it('keeps a proof\'s own under a style from before them, and takes them off under one that states none', () => {
    expect(normalizeProofStyle({}).watermarks).toBeNull();
    const target = { panels: [], shapes: [], watermarks: marks };
    applyProofStyle(target, { bg: '#000000' });
    expect(target.watermarks).toEqual(marks);
    applyProofStyle(target, { watermarks: [] });
    expect(target.watermarks).toEqual([]);
  });
});

describe('where a repeated watermark\'s copies stand', () => {
  it('puts one on the centre and covers the page\'s corners whichever way it is turned', () => {
    const at = tileCenters(1200, 800, 200, 40, 2);
    expect(at).toContainEqual({ x: 0, y: 0 });
    const reach = Math.hypot(1200, 800) / 2;
    expect(Math.max(...at.map((p) => p.x))).toBeGreaterThan(reach);
    expect(Math.min(...at.map((p) => p.x))).toBeLessThan(-reach);
    expect(Math.max(...at.map((p) => p.y))).toBeGreaterThan(reach - 40);
    expect(Math.min(...at.map((p) => p.y))).toBeLessThan(-(reach - 40));
  });

  it('shifts every other row by half a step, like bricks', () => {
    const at = tileCenters(1000, 1000, 100, 20, 1);
    const row = (y) => at.filter((p) => p.y === y).map((p) => p.x);
    expect(row(0)).toContain(0);
    expect(row(40)).toContain(60);
    expect(row(40)).not.toContain(0);
  });

  it('spreads out rather than draw past TILE_MAX copies on a huge page', () => {
    const at = tileCenters(20_000, 20_000, 30, 10, 0.3);
    expect(at.length).toBeLessThanOrEqual(TILE_MAX);
    expect(at.length).toBeGreaterThan(TILE_MAX / 2);
  });
});

describe('the nodes the watermarks draw', () => {
  const page = { width: 1000, height: 600, face: 'Inter' };
  const logo = { naturalWidth: 200, naturalHeight: 100 };

  it('draws a repeated one as a single shape over the whole page that no press lands on', () => {
    const [{ node }] = watermarkNodes(FakeKonva, [newWatermark({ text: 'DRAFT' })], page);
    expect(node.className).toBe('Shape');
    expect(node.attrs).toMatchObject({ x: 0, y: 0, width: 1000, height: 600, listening: false, opacity: 0.25 });
  });

  it('lays one once with its centre at its place, turned about it', () => {
    const once = { ...newWatermark({ text: 'DRAFT' }), tile: false, x: 0.25, y: 0.5, angle: 15, size: 40 };
    const [{ node }] = watermarkNodes(FakeKonva, [once], page);
    expect(node.className).toBe('Text');
    expect(node.attrs).toMatchObject({ x: 250, y: 300, rotation: 15, text: 'DRAFT', fontSize: 40, fontStyle: 'bold' });
    expect(node.attrs.offsetX).toBe(node.width() / 2);
    const [{ node: picture }] = watermarkNodes(FakeKonva, [{ ...once, kind: 'logo' }], { ...page, logo });
    expect(picture.className).toBe('Image');
    expect(picture.attrs).toMatchObject({ width: 80, height: 40, offsetX: 40, offsetY: 20 });
  });

  it('draws nothing for one with no words, or for the logo while none is saved', () => {
    expect(watermarkNodes(FakeKonva, [newWatermark({ text: '  ' }), newWatermark({ kind: 'logo' })], page)).toEqual([]);
  });

  it('turns a drop back into a share of the page, inside it', () => {
    expect(watermarkPlace(250, 300, 1000, 600)).toEqual({ x: 0.25, y: 0.5 });
    expect(watermarkPlace(-50, 900, 1000, 600)).toEqual({ x: 0, y: 1 });
  });

  it('are drawn last on the template\'s sample, over the signature', () => {
    const layer = new FakeKonva.Layer();
    const proof = sampleProof({ watermarks: [newWatermark({ text: 'DRAFT' })], azimutMark: { anchor: 'br' } });
    const drawn = drawPage(FakeKonva, layer, proof, {});
    expect(drawn.watermarks).toHaveLength(1);
    expect(layer.children.at(-1)).toBe(drawn.watermarks[0].node);
  });
});

describe('what the watermark settings say on hover', () => {
  it('says one short clause per setting, in the terse register of the app', () => {
    for (const [key, text] of Object.entries(WATERMARK_HELP)) {
      expect(text, key).toMatch(/^[A-Z]/);
      expect(text, key).not.toMatch(/\.$/);
      expect(text, key).not.toContain('—');
      expect(text.length, key).toBeLessThanOrEqual(90);
    }
  });

  it('has no text left that no setting shows, and no setting without one', () => {
    for (const key of Object.keys(WATERMARK_HELP)) expect(list.includes(`HELP.${key}}`), key).toBe(true);
    const rows = [...list.matchAll(/<(?:label|div) class="wml-(?:slider|seg)"([^>]*)>/g)];
    expect(rows.length).toBeGreaterThanOrEqual(6);
    for (const [row, attrs] of rows) expect(attrs, row).toContain('title={HELP.');
  });
});
