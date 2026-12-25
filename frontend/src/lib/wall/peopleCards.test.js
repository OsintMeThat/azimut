import { describe, expect, it } from 'vitest';
import { APART, cardsOf, coordsIn, coreOf, entityFor, frameOf, freeSpot, guessType, isUnit, nextCard, shapeOf, sizeOf, snap, standOff } from './peopleCards.js';
import { touch } from './camera.svelte.js';
import { emptySpec } from './spec.js';

describe('what a card is drawn as', () => {
  it('tells a unit from a company by what it says of itself, or by its place in a force drawn here', () => {
    const company = { id: 'halven', type: 'organization', attrs: {} };
    expect(shapeOf(company)).toBe('organization');
    expect(shapeOf({ ...company, attrs: { echelon: 'Bde' } })).toBe('unit');
    const spec = emptySpec();
    spec.orbat.sides.halven = 'hostile';
    expect(isUnit(company, spec)).toBe(true);
  });
  it('draws a file by its picture when it has one', () => {
    expect(['image', 'video', 'audio'].map((kind) => shapeOf({ type: 'media', attrs: { kind } }))).toEqual(['picture', 'picture', 'doc']);
    expect(shapeOf({ type: 'phone' })).toBe('chip');
    expect(shapeOf({ type: 'whatever' })).toBe('doc');
  });
  it('leaves out what left the case, and keeps its place', () => {
    const spec = emptySpec();
    spec.people.cards = { a: { x: 1, y: 2 }, gone: { x: 9, y: 9 } };
    spec.people.free = [{ id: 'f1', kind: 'note', text: 'Who paid?', x: 0, y: 0 }];
    expect(cardsOf(spec, { a: { id: 'a', type: 'person' } }).map((card) => [card.id, card.shape, card.x])).toEqual([['a', 'person', 1], ['f1', 'note', 0]]);
    expect(spec.people.cards.gone).toEqual({ x: 9, y: 9 });
  });
  it('makes a note as tall as its words', () => {
    const [short, long] = ['Who paid?', 'The register shows no contract at all for the trucks. '.repeat(5)].map((text) => sizeOf({ kind: 'note', text }).h);
    expect(short).toBe(76);
    expect(long).toBeGreaterThan(150);
    // under a theory of two lines, what weighs for it and against it is seen whole
    expect(sizeOf({ kind: 'theory', text: 'Someone else used her badge' }).h).toBeGreaterThanOrEqual(140);
  });
});

describe('what a typed line names', () => {
  it('is read off how it is written', () => {
    const said = { '@halst_41': 'account', 'a.b@example.org': 'email', '+00 555 0142': 'phone', 'HV 2207': 'vehicle', '-38.2154, 71.4402': 'place', '203.0.113.7': 'ip',
      'example.org': 'domain', 'Halven Freight': 'organization', '41st Brigade': 'organization', 'Toll Pass': 'place', 'Who paid for the trucks?': 'note', 'Ilen Vescar': 'person' };
    expect(Object.fromEntries(Object.keys(said).map((text) => [text, guessType(text)]))).toEqual(said);
  });
  it('files what the name itself says', () => {
    expect(entityFor('41st Mechanized Brigade')).toMatchObject({ type: 'organization', attrs: { echelon: 'brigade' } });
    expect(entityFor('Sales Division', 'organization').attrs).toEqual({});
    expect(entityFor('HV 2207')).toEqual({ type: 'vehicle', label: 'HV 2207', attrs: { plate: 'HV 2207' } });
    expect(entityFor(' -38.2154, 71.4402 ')).toEqual({ type: 'place', label: '-38.2154, 71.4402', attrs: { lat: -38.2154, lon: 71.4402 } });
    expect(coordsIn('95.1, 20.2')).toBe(null);
    expect(coordsIn('12 34')).toBe(null);
  });
  it('knows a company by the words companies take, and nobody else by them', () => {
    for (const name of ['Quill Holdings', 'Vance Shipping', 'Marr & Falk Ltd', 'Northern Transport BV', 'Quillmere Archives', 'Coastal Logistics', 'Vescar Partners LLP']) expect([name, guessType(name)]).toEqual([name, 'organization']);
    for (const name of ['Ilse Corvane', 'Peter Vance', 'Holda Pressman', 'Marc Olin']) expect([name, guessType(name)]).toEqual([name, 'person']);
    for (const name of ['8 Tannery Lane', 'Port of Halst']) expect([name, guessType(name)]).toEqual([name, 'place']);
  });
});

describe('where a card goes', () => {
  const box = (x, y, w = 100, h = 60, id = `${x},${y}`) => ({ id, x, y, w, h });
  it('leaves room for the words of a tie between a card and the one it is let go beside', () => {
    const [from, size] = [box(0, 0, 200, 60), { w: 200, h: 60 }];
    expect(standOff(from, { x: 230, y: 34 }, size).x - size.w / 2 - 200).toBeCloseTo(APART.x, 5);
    expect(standOff(from, { x: 104, y: 90 }, size).y - size.h / 2 - 60).toBeCloseTo(APART.y, 5);
    // far enough already, it stands where it was let go
    expect(standOff(from, { x: 700, y: 300 }, size)).toEqual({ x: 700, y: 300 });
  });
  it('can keep more room beside a card than above it', () => {
    const at = freeSpot({ x: 0, y: 0 }, { w: 100, h: 60 }, [box(-50, -30)], APART);
    const [aside, above] = [Math.max(at.x - 50, -50 - at.x - 100), Math.max(at.y - 30, -30 - at.y - 60)];
    expect(aside >= APART.x || above >= APART.y).toBe(true);
  });
  it('gives a place its name to keep clear of, as wide as it is written', () => {
    const place = (label) => coreOf({ x: 0, y: 0, w: 130, h: 74, shape: 'place', entity: { label } });
    expect(place('Halst').name.w).toBeLessThan(place('8 Tannery Lane').name.w);
    expect(place('Halst').name.x + place('Halst').name.w / 2).toBeCloseTo(65, 5);
    expect(coreOf({ x: 0, y: 0, w: 200, h: 60, shape: 'person' }).name).toBeUndefined();
  });
  it('finds the nearest spot that touches nothing', () => {
    const others = [box(-50, -30), box(80, -30), box(-180, -30)];
    const at = freeSpot({ x: 0, y: 0 }, { w: 100, h: 60 }, others, 20);
    expect(others.some((other) => touch({ ...at, w: 100, h: 60 }, other, 20))).toBe(false);
    expect(Math.hypot(at.x + 50, at.y + 30)).toBeLessThan(220);
    expect(freeSpot({ x: 0, y: 0 }, { w: 100, h: 60 }, [])).toEqual({ x: -50, y: -30 });
  });
  it('catches the edges and the middles of its neighbours, and shows the line', () => {
    const caught = snap(box(203, 104), [box(0, 100), box(200, 300)], 6);
    expect([caught.dx, caught.dy]).toEqual([-3, -4]);
    expect(caught.guides.map((guide) => guide.axis)).toEqual(['x', 'y']);
    expect(snap(box(230, 150), [box(0, 100)], 6)).toEqual({ dx: 0, dy: 0, guides: [] });
  });
  it('goes to the next card in a direction', () => {
    const cards = [box(0, 0, 100, 60, 'a'), box(300, 10, 100, 60, 'b'), box(260, 400, 100, 60, 'c')];
    expect(nextCard(cards[0], cards, [1, 0]).id).toBe('b');
    expect(nextCard(cards[0], cards, [0, 1]).id).toBe('c');
    expect(nextCard(cards[0], cards, [-1, 0])).toBe(null);
  });
  it('frames a group round its cards', () => {
    expect(frameOf([box(0, 0), box(200, 100)])).toEqual({ x: -18, y: -24, w: 336, h: 202 });
    expect(frameOf([])).toBe(null);
  });
});
