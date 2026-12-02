/**
 * The typefaces a proof is set in, the analyst's own among them: an own family's id is
 * kept whether or not this computer holds it, drawn in the system font when it does
 * not, and listed in the menus after the shipped faces.
 */
import { afterEach, describe, expect, it, vi } from 'vitest';
import {
  DEFAULT_PROOF_FONT, PROOF_FONTS, fontStack, isOwnFontId, loadProofFont, ownFontMissing, proofFontChoices,
  proofFontId, proofFontLabel,
} from './proofFonts.js';
import { normalizeProofStyle } from './composer.js';

/** A library as `fontLibrary.svelte.js` answers, read or not yet. */
function library(families = [], { loaded = true } = {}) {
  return {
    families,
    loaded,
    load: vi.fn(async () => families),
    find: (id) => families.find((family) => family.id === id) ?? null,
  };
}
const TEST_SANS = { id: 'own:test-sans', family: 'Test Sans', faces: [{ key: 'a'.repeat(16), weight: [400, 400], style: 'normal' }] };

afterEach(() => { vi.unstubAllGlobals(); });

describe('a proof font id', () => {
  it('keeps a shipped face and the system font', () => {
    for (const font of PROOF_FONTS) expect(proofFontId(font.id)).toBe(font.id);
    expect(DEFAULT_PROOF_FONT).toBe('inter');
  });

  it('keeps an own family whether or not this computer holds it', () => {
    expect(proofFontId('own:test-sans')).toBe('own:test-sans');
    expect(proofFontId('own:source-serif-4')).toBe('own:source-serif-4');
    expect(normalizeProofStyle({ font: 'own:gone-sans' }).font).toBe('own:gone-sans');
  });

  it('reads anything else as the system font, as before', () => {
    for (const id of [undefined, null, '', 'comic-sans', 'own:', 'own:Test Sans', 'own:../x', `own:${'a'.repeat(60)}`, 42]) {
      expect(proofFontId(id), String(id)).toBe('system');
      expect(isOwnFontId(id), String(id)).toBe(false);
    }
  });
});

describe('the family a canvas sets words in', () => {
  it('is the shipped face, an own family by its page name, or the system font', () => {
    expect(fontStack('barlow')).toBe('"Barlow Condensed", system-ui, sans-serif');
    expect(fontStack('system')).toBe('system-ui, sans-serif');
    expect(fontStack('comic-sans')).toBe('system-ui, sans-serif');
    // a family this computer lacks is not in the page, so the system font after it draws
    expect(fontStack('own:test-sans')).toBe('"azimut-own-test-sans", system-ui, sans-serif');
  });
});

describe('an own font this computer lacks', () => {
  it('is missing only once the library is read and does not hold it', () => {
    expect(ownFontMissing('own:test-sans', library([TEST_SANS]))).toBe(false);
    expect(ownFontMissing('own:gone-sans', library([TEST_SANS]))).toBe(true);
    expect(ownFontMissing('own:gone-sans', library([], { loaded: false }))).toBe(false);
    expect(ownFontMissing('inter', library([]))).toBe(false);
    expect(ownFontMissing('comic-sans', library([]))).toBe(false);
  });

  it('is named by its family when held, by its id\'s words when not', () => {
    expect(proofFontLabel('own:test-sans', library([TEST_SANS]))).toBe('Test Sans');
    expect(proofFontLabel('own:gone-sans', library([TEST_SANS]))).toBe('gone-sans');
    expect(proofFontLabel('barlow', library())).toBe('Barlow Condensed');
    expect(proofFontLabel('comic-sans', library())).toBe("This computer's font");
  });
});

describe('what a font menu lists', () => {
  it('the shipped faces, then the analyst\'s families', () => {
    const choices = proofFontChoices('inter', library([TEST_SANS]));
    expect(choices.shipped).toBe(PROOF_FONTS);
    expect(choices.own).toEqual([{ id: 'own:test-sans', label: 'Test Sans' }]);
    expect(choices.missing).toBeNull();
  });

  it('and the own family a proof keeps when this computer lacks it, so the menu shows it', () => {
    expect(proofFontChoices('own:gone-sans', library([TEST_SANS])).missing).toEqual({ id: 'own:gone-sans', label: 'gone-sans' });
    expect(proofFontChoices('own:test-sans', library([TEST_SANS])).missing).toBeNull();
    expect(proofFontChoices('comic-sans', library([])).missing).toBeNull();
  });
});

describe('waiting for a face before measuring', () => {
  it('loads both weights of an own family once the library is read', async () => {
    const load = vi.fn(async () => []);
    vi.stubGlobal('document', { fonts: { load } });
    const held = library([TEST_SANS]);

    await loadProofFont('own:test-sans', held);

    expect(held.load).toHaveBeenCalled();
    expect(load.mock.calls.map(([font]) => font)).toEqual(['400 16px "azimut-own-test-sans"', '700 16px "azimut-own-test-sans"']);
  });

  it('asks for nothing when the family is not held, and loads a shipped face as before', async () => {
    const load = vi.fn(async () => []);
    vi.stubGlobal('document', { fonts: { load } });

    await loadProofFont('own:gone-sans', library([TEST_SANS]));
    expect(load).not.toHaveBeenCalled();

    await loadProofFont('barlow', library());
    expect(load.mock.calls.map(([font]) => font)).toEqual(['400 16px "Barlow Condensed"', '700 16px "Barlow Condensed"']);
  });
});
