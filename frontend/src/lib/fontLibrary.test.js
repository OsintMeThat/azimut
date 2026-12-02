/**
 * The font library in the page: each face registered as a `FontFace` of its family,
 * at the weight and style it was drawn for, and let go with its family.
 */
import { describe, expect, it, vi } from 'vitest';
import { createFontLibrary, isOwnFontId, ownFontFamily, ownFontUrl } from './fontLibrary.svelte.js';

class FakeFace {
  constructor(family, source, descriptors) {
    Object.assign(this, { family, source, ...descriptors });
  }
}

const FAMILIES = [
  { id: 'own:test-sans', family: 'Test Sans', faces: [
    { key: '1111111111111111', subfamily: 'Regular', weight: [400, 400], style: 'normal', format: 'ttf' },
    { key: '2222222222222222', subfamily: 'Bold Italic', weight: [700, 700], style: 'italic', format: 'otf' },
  ] },
  { id: 'own:wide-sans', family: 'Wide Sans', faces: [
    { key: '3333333333333333', subfamily: 'Regular', weight: [100, 900], style: 'normal', format: 'ttf' },
  ] },
];

function harness(families = FAMILIES) {
  const page = new Set();
  const api = {
    get: vi.fn(async () => ({ families })),
    post: vi.fn(async (path, body) => (path === '/api/fonts/remove'
      ? { removed: body.families.length, families: families.filter((family) => !body.families.includes(family.id)) }
      : { added: [{ key: '4444444444444444' }], already: 1, skipped: [{ name: 'notes.txt', reason: 'this file is not a TrueType or OpenType font' }] })),
  };
  const fonts = createFontLibrary({ api, fonts: () => page, Face: FakeFace });
  return { page, api, fonts };
}

describe('the analyst\'s fonts in the page', () => {
  it('registers every face under its family\'s page name, weight and style', async () => {
    const { page, fonts } = harness();
    await fonts.load();

    expect(fonts.loaded).toBe(true);
    expect(fonts.find('own:test-sans').family).toBe('Test Sans');
    expect([...page].map((face) => [face.family, face.source, face.weight, face.style])).toEqual([
      ['azimut-own-test-sans', 'url(/api/fonts/1111111111111111)', '400', 'normal'],
      ['azimut-own-test-sans', 'url(/api/fonts/2222222222222222)', '700', 'italic'],
      ['azimut-own-wide-sans', 'url(/api/fonts/3333333333333333)', '100 900', 'normal'],
    ]);
  });

  it('registers a face once, however often the library is read', async () => {
    const { page, fonts } = harness();
    await fonts.load();
    await fonts.load(true);

    expect(page.size).toBe(3);
  });

  it('lets a removed family\'s faces go', async () => {
    const { page, api, fonts } = harness();
    await fonts.load();

    expect(await fonts.remove(['own:test-sans'])).toBe(1);

    expect(api.post).toHaveBeenCalledWith('/api/fonts/remove', { families: ['own:test-sans'] });
    expect(fonts.families.map((family) => family.id)).toEqual(['own:wide-sans']);
    expect([...page].map((face) => face.family)).toEqual(['azimut-own-wide-sans']);
  });

  it('sends files in batches, keeps one past the cap here, and reads the library again', async () => {
    const { api, fonts } = harness();
    const heavy = new File(['x'], 'Huge.ttf');
    Object.defineProperty(heavy, 'size', { value: 21 * 1024 * 1024 });
    const files = [...Array.from({ length: 21 }, (_, index) => new File(['x'], `Face${index}.ttf`)), heavy];
    const steps = [];

    const answer = await fonts.importFiles(files, (sent, total) => steps.push([sent, total]));

    expect(api.post.mock.calls.filter(([path]) => path === '/api/fonts').map(([, form]) => form.getAll('files').length)).toEqual([20, 1]);
    expect(steps).toEqual([[20, 21], [21, 21]]);
    expect(answer.added).toHaveLength(2);
    expect(answer.already).toBe(2);
    expect(answer.skipped.map((item) => item.name)).toEqual(['Huge.ttf', 'notes.txt', 'notes.txt']);
    expect(api.get).toHaveBeenCalledWith('/api/fonts');
  });

  it('keeps out what the server never names a family by', async () => {
    const { fonts } = harness([{ id: 'own:Bad Id', family: 'Bad', faces: [] }, { id: 'own:ok', family: 'Ok' }]);
    await fonts.load();

    expect(fonts.families).toEqual([]);
  });
});

describe('an own font id', () => {
  it('is the family\'s name in plain words after own:', () => {
    expect(isOwnFontId('own:source-serif-4')).toBe(true);
    expect(ownFontFamily('own:source-serif-4')).toBe('azimut-own-source-serif-4');
    expect(ownFontUrl('1111111111111111')).toBe('/api/fonts/1111111111111111');
  });
});
