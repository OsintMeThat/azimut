// @vitest-environment happy-dom
import { readFileSync } from 'node:fs';
import { describe, expect, it } from 'vitest';
import { MARK } from '../brandMark.js';
import { cut, legendOf, PAINT, strokeOf, wallPage, wrap } from './pictureDraw.js';
import { SIDE_COLOURS } from './symbols.js';

const card = (id, x, more = {}) => ({ id, kind: 'person', x, y: 0, w: 120, h: 150, folded: false, ...more });
const says = (name, more = {}) => ({ name, label: name, under: '', type: 'person', family: 'actor', picture: null, ...more });
const tie = (from, to, more = {}) => ({ id: `${from}-${to}`, kind: 'tie', path: 'M120 75L300 75', from, to, label: 'leads', lx: 210, ly: 75, confidence: 3, waiting: false, disputed: false, side: 0, ...more });
const DRAWING = { box: { x: 0, y: -20, w: 420, h: 190 }, zones: [], cards: [card('a', 0), card('b', 300)], edges: [tie('a', 'b')] };
const CARDS = new Map([['a', says('Radko Vescar')], ['b', says('Ilen Corin')]]);
const page = (more = {}) => wallPage({ drawing: DRAWING, cards: CARDS, title: 'Harbour ring', lines: ['People and links, on 3 Sep 2016'], ...more });
const doc = ({ svg }) => new DOMParser().parseFromString(svg, 'image/svg+xml');
const written = (made) => [...doc(made).querySelectorAll('text')].map((one) => one.textContent.replace(/[\u2066-\u2069]/g, ''));

describe('the wall as a page', () => {
  it('writes the title, the day it was read at, every name and the words of a tie', () => {
    const made = page();
    expect(written(made)).toEqual(expect.arrayContaining(['Harbour ring', 'People and links, on 3 Sep 2016', 'Radko Vescar', 'Ilen Corin', 'leads', 'Certain']));
    expect(doc(made).querySelector('parsererror')).toBe(null);
    expect(made.width).toBeGreaterThanOrEqual(620);
  });

  it('writes the colours of either theme into the file, the app’s own', () => {
    const css = readFileSync('src/app.css', 'utf8');
    const block = (from) => css.slice(css.indexOf(from), css.indexOf('\n}', css.indexOf(from)));
    const tokens = { dark: block(':root {'), light: block(":root[data-theme='light'] {") };
    const read = (theme, name) => new RegExp(`--${name}:\\s*(#[0-9a-f]{6})`).exec(tokens[theme])?.[1] ?? read('dark', name);
    for (const theme of ['dark', 'light']) expect(PAINT[theme]).toEqual(Object.fromEntries(Object.keys(PAINT[theme]).map((name) => [name, read(theme, name)])));
    expect(page({ theme: 'light' }).svg).toContain(`fill="${PAINT.light['bg-0']}"`);
    expect(page().svg).not.toMatch(/var\(--/);
  });

  it('heads a force inside its ground, and names a group on the edge of its own', () => {
    const drawing = { ...DRAWING, zones: [{ id: 'z', x: 0, y: -20, w: 420, h: 190, title: 'Orsenian Army', under: '13 units · 19 lost', side: 'hostile', tint: null }] };
    const at = (made) => Number([...doc(made).querySelectorAll('text')].find((one) => one.textContent.includes('Orsenian Army')).getAttribute('y'));
    expect(at(page({ drawing, forces: true }))).toBeGreaterThan(0);
    expect(at(page({ drawing }))).toBeLessThan(-10);
    expect(page({ drawing, forces: true }).svg).toContain('19 lost</tspan>');
  });

  it('stands the crest of a force before its name, whole', () => {
    const zone = { id: 'z', type: 'organization', x: 0, y: -20, w: 420, h: 190, title: 'Orsenian Army', under: '13 units', side: 'hostile', tint: null };
    const made = (picture) => doc(page({ drawing: { ...DRAWING, zones: [{ ...zone, picture }] }, forces: true }));
    const left = (at) => Number([...at.querySelectorAll('text')].find((one) => one.textContent.includes('Orsenian Army')).getAttribute('x'));
    const worn = made('data:image/png;base64,AAAA');
    expect(left(worn) - left(made(null))).toBe(46);
    expect(worn.querySelector('image').getAttribute('preserveAspectRatio')).toBe('xMidYMid meet');
    expect(made(null).querySelector('image')).toBe(null);
  });

  it('writes the role of who leads whole or not at all', () => {
    const led = (role) => page({ drawing: { ...DRAWING, cards: [card('u', 0, { kind: 'unit', w: 270, h: 90 })], edges: [] }, cards: new Map([['u', says('3rd Battalion', { type: 'organization', side: 'hostile', lead: { name: 'Oren Falk', label: 'Oren Falk', role, type: 'person', picture: null } })]]) }).svg;
    expect(led('Major')).toContain('Oren Falk · Major');
    const long = led('Acting deputy commander for the rear area');
    expect(long).toContain('Oren Falk<');
    expect(long).not.toContain('Acting');
  });

  it('writes what a unit lost in the colour of a loss', () => {
    const made = page({ drawing: { ...DRAWING, cards: [card('u', 0, { kind: 'unit', w: 270, h: 90 })], edges: [] }, cards: new Map([['u', says('3rd Battalion', { type: 'organization', under: '36 seen · 10 lost', side: 'hostile' })]]) });
    expect(made.svg).toContain(`<tspan fill="${PAINT.dark.danger}">10 lost</tspan>`);
  });

  it('carries the Azimut mark, in the ink of its theme', () => {
    const { west, east } = MARK;
    for (const theme of ['dark', 'light']) {
      const { svg } = page({ theme });
      expect(svg).toContain(`<path d="${west}" fill="${PAINT[theme]['text-1']}"/>`);
      expect(svg).toContain(`<path d="${east}"`);
    }
  });

  it('holds no word of what is cut out of it', () => {
    const drawing = { ...DRAWING, cards: [...DRAWING.cards, card('c', 900), card('d', 1100)], edges: [...DRAWING.edges, tie('c', 'd', { label: 'owes money to', lx: 1060 })] };
    const cards = new Map([...CARDS, ['c', says('Oren Falk')], ['d', says('Josse Venn')]]);
    const made = page({ drawing, cards, region: { x: 0, y: -20, w: 420, h: 190 } });
    expect(made.svg).not.toContain('Oren');
    expect(made.svg).not.toContain('owes money');
    expect(made.svg).toContain('Radko Vescar');
  });

  it('draws a bar for a name that is hidden, and keeps nothing of it', () => {
    const made = page({ cards: new Map([['a', says(null, { label: 'Radko Vescar' })], ['b', says('Ilen Corin')]]) });
    expect(made.svg).not.toContain('Radko');
    expect(made.svg).not.toContain('>RV<');
  });

  it('escapes what was typed, and carries pictures as data alone', () => {
    const picture = 'data:image/jpeg;base64,AAAA';
    const made = page({ title: '<b>Ring</b> & "co"', cards: new Map([['a', says('A <script>', { picture })], ['b', says('B')]]) });
    expect(doc(made).querySelector('parsererror')).toBe(null);
    expect(doc(made).querySelector('script')).toBe(null);
    expect([...made.svg.matchAll(/href="([^"]*)"/g)].map(([, href]) => href)).toEqual([picture]);
  });

  it('writes a label that stands for nobody of the case', () => {
    const drawing = { ...DRAWING, cards: [...DRAWING.cards, card('ghost', 150, { kind: 'ghost', y: 20, w: 100, h: 26 })] };
    expect(written(page({ drawing, cards: new Map([...CARDS, ['ghost', { name: 'Parents unknown', ghost: true }]]) }))).toContain('Parents unknown');
  });

  it('is the drawing alone for the list of walls', () => {
    const made = wallPage({ drawing: DRAWING, cards: CARDS, title: 'Harbour ring', bare: true });
    expect(written(made)).not.toContain('Harbour ring');
    expect([made.width, made.height]).toEqual([420, 190]);
  });
});

describe('what the page explains', () => {
  const kinds = (edges, shown = [], cards = new Map()) => legendOf({ edges, shown, cards }).map((entry) => entry.label);
  it('only what is on it', () => {
    expect(kinds([tie('a', 'b')])).toEqual(['Certain']);
    expect(kinds([tie('a', 'b', { confidence: 0 }), tie('a', 'b', { confidence: 2, disputed: true })])).toEqual(['Probable, or not rated', 'Two answers']);
    expect(kinds([tie('a', 'b', { waiting: true }), tie('a', 'n', { kind: 'line' })])).toEqual(['Proposed, not checked', 'Drawn on this wall only']);
    expect(kinds([tie('a', 'b', { past: true, confidence: 3 })])).toEqual(['Over by that day']);
    expect(kinds([])).toEqual([]);
  });

  it('names the sides of the units drawn', () => {
    const unit = { ...card('u', 0), kind: 'unit' };
    expect(kinds([], [unit], new Map([['u', { side: 'hostile' }]]))).toEqual(['Hostile']);
  });

  it('dashes what is only possible, and reddens what is ruled out', () => {
    const paint = PAINT.dark;
    expect(strokeOf(tie('a', 'b', { confidence: 1 }), paint, SIDE_COLOURS.dark).dash).toBeTruthy();
    expect(strokeOf(tie('a', 'b', { confidence: -1 }), paint, SIDE_COLOURS.dark).stroke).toBe(paint.danger);
    expect(strokeOf(tie('a', 'b', { waiting: true }), paint, SIDE_COLOURS.dark).stroke).toBe(paint.accent);
  });
});

describe('words in a box', () => {
  it('end on an ellipsis rather than over the edge', () => {
    expect(cut('Radko', 400, 12)).toBe('Radko');
    expect(cut('3rd Independent Assault Battalion of the Orsenian Army', 90, 12)).toMatch(/^3rd.*…$/);
    const lines = wrap('3rd Independent Assault Battalion of the Orsenian Army', 110, 12, { most: 2 });
    expect(lines).toHaveLength(2);
    expect(lines[1]).toMatch(/…$/);
  });
});
