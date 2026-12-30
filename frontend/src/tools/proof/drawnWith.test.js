import { describe, expect, it } from 'vitest';
import { drawnWith } from './drawnWith.js';

const settings = { program: 'ProofComposer-a1.js', handle: '@desk', logo: '12.0', coordFormat: 'dd', badges: new Map() };

describe('what a picture was drawn with', () => {
  it('is one mark for a page that prints none of it, whatever Settings holds', () => {
    const mark = drawnWith({ ...settings, watermarks: [] });
    expect(mark).toMatch(/^[0-9a-f]{16}$/);
    expect(drawnWith({ ...settings, handle: '', signatureText: { size: 20 } })).toBe(mark);
  });

  it.each([
    ['the program that drew it', {}, { program: 'ProofComposer-b2.js' }],
    ['its own font found again', { fontMissing: true }, { fontMissing: false }],
    ['the handle', { signatureText: { size: 20 } }, { handle: '@other' }],
    ['the logo', { signature: { anchor: 'br' } }, { logo: '13.0' }],
    ['the logo of a watermark', { watermarks: [{ kind: 'logo' }] }, { logo: '13.0' }],
    ['the way coordinates are written', { footerCoords: true }, { coordFormat: 'dms' }],
    ['the times of its badges', { badges: new Map([['p1', '0:04']]) }, { badges: new Map([['p1', '0:05']]) }],
  ])('moves with %s, and never names it', (_what, page, changed) => {
    const mark = drawnWith({ ...settings, ...page });
    expect(mark).toMatch(/^[0-9a-f]{16}$/);
    expect(drawnWith({ ...settings, ...page })).toBe(mark);
    expect(drawnWith({ ...settings, ...page, ...changed })).not.toBe(mark);
  });

  it('stays put when what changed is not printed', () => {
    const page = { signature: { anchor: 'br' } };
    expect(drawnWith({ ...settings, ...page, handle: '@other', coordFormat: 'dms' })).toBe(drawnWith({ ...settings, ...page }));
  });
});
