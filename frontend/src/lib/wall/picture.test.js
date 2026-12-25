import { describe, expect, it, vi } from 'vitest';
import { dayOf, readFacts } from './day.js';
import { cardsOfDrawing, hider, onScreen, readPictures, wallPicture } from './picture.js';
import { emptySpec } from './spec.js';

const person = (id, label, more = {}) => ({ id, type: 'person', label, attrs: {}, status: 'confirmed', picture: `images/${id}.png`, ...more });
const SCENE = {
  entities: {
    radko: person('radko', 'Radko Vescar', { attrs: { aliases: 'Kestrel, R.V.' } }), ilen: person('ilen', 'Ilen Corin'),
    bde: { id: 'bde', type: 'organization', label: '41st Brigade', attrs: { echelon: 'brigade', arm: 'mechanized' }, status: 'confirmed', picture: 'images/crest.png' },
  },
  links: [{ id: 'k', type: 'associated-with', from: 'radko', to: 'ilen', confidence: 2, nature: 'seen with Kestrel', status: 'confirmed' }],
  statements: [{ id: 'e', states: 'ended', about: 'bde', joins: null, when: { raw: '2016-05-03', start: '2016-05-03', end: null }, status: 'confirmed', cites: [] }], sources: {},
};
const at = (id, x, more) => ({ id, kind: SCENE.entities[id]?.type ?? 'free', x, y: 0, w: 120, h: 150, folded: false, ...more });
const DRAWING = {
  box: { x: 0, y: 0, w: 700, h: 150 }, zones: [{ id: 'z', x: 0, y: 0, w: 300, h: 150, title: 'Around Vescar', side: null, tint: null }],
  cards: [at('radko', 0), at('ilen', 200), at('bde', 400, { kind: 'unit' }), at('n1', 560)],
  edges: [{ id: 'k', kind: 'tie', path: 'M120 75L200 75', from: 'radko', to: 'ilen', label: 'seen with Kestrel', lx: 160, ly: 75, confidence: 2, waiting: false, disputed: false, side: 0 }],
};
function wallAt(day = '2016-09-03') {
  const spec = emptySpec();
  spec.day = day;
  spec.people.free = [{ id: 'n1', kind: 'note', text: 'Ask Ilen about the kiln', x: 0, y: 0 }];
  const facts = readFacts(SCENE);
  return { facts, day: dayOf(day), nameOf: (id) => SCENE.entities[id]?.label ?? '', state: { caseId: 'c1', title: 'Harbour ring', spec, scene: SCENE } };
}
const read = vi.fn(async (src, { blurred }) => `data:image/jpeg;base64,${blurred ? 'BLUR' : 'FACE'}`);
const draw = (more) => wallPicture({ wall: wallAt(), drawing: DRAWING, read, known: new Map(), ...more });

describe('the wall as a picture', () => {
  it('says the day it was read at, on the page and in the name of the file', async () => {
    const page = await draw();
    expect(page.svg).toContain('People and links, on 3 Sep 2016');
    expect(page.filename).toBe('Harbour ring 3 Sep 2016');
    expect(page.title).toBe('Harbour ring');
    expect((await draw({ names: false, faces: false })).filename).toBe('Harbour ring 3 Sep 2016 Names and faces hidden');
    const wall = wallAt();
    wall.state.spec.view = 'family';
    expect((await draw({ wall })).filename).toBe('Harbour ring Family tree 3 Sep 2016');
    const long = (more) => draw({ wall, title: 'Everybody seen around the harbour between the fire and the trial', ...more }).then((made) => made.filename);
    expect(await long({ names: false })).toMatch(/^Everybody seen.* Family tree 3 Sep 2016 Names hidden$/);
    expect(await long()).not.toBe(await long({ faces: false }));
  });

  it('hides names everywhere they are written: cards, ties, notes, groups, the title', async () => {
    const page = await draw({ names: false, title: 'The Vescar ring' });
    for (const said of ['Radko', 'Vescar', 'Kestrel', 'Ilen', 'Corin']) expect(`${page.svg} ${page.filename} ${page.title}`).not.toContain(said);
    expect(page.svg).toContain('41st Brigade');
    expect(page.svg).toContain('Names hidden');
  });

  it('shows who leads a unit of the order of battle, hidden with the names and the faces', async () => {
    const wall = wallAt('2016-01-01');
    wall.state.spec.view = 'orbat';
    wall.state.scene = { ...SCENE, links: [{ id: 'l', type: 'leads', from: 'radko', to: 'bde', confidence: 2, nature: null, status: 'confirmed' }], statements: [] };
    wall.facts = readFacts(wall.state.scene);
    const drawing = { ...DRAWING, zones: [{ id: 'bde', x: 380, y: -80, w: 320, h: 260, title: 'Orsenian Army', side: 'hostile', tint: null }], cards: [at('bde', 400, { kind: 'unit', w: 280, h: 92, under: 'Radko Vescar' })], edges: [] };
    read.mockClear();
    const page = await wallPicture({ wall, drawing, read, known: new Map() });
    expect(page.svg.match(/Radko Vescar/g)).toHaveLength(1);
    expect(page.svg).toContain('Mechanized');
    expect(page.svg).toContain('base64,FACE');
    const hidden = await wallPicture({ wall, drawing, read, known: new Map(), names: false, faces: false });
    expect(hidden.svg).not.toContain('Radko');
    expect(read.mock.calls.map(([src, { blurred }]) => [src.includes('radko'), blurred]).filter(([lead]) => lead)).toEqual([[true, false], [true, true]]);
  });

  it('blurs a face in the picture written, and leaves a crest', async () => {
    read.mockClear();
    const page = await draw({ faces: false });
    expect(read.mock.calls.map(([src, { blurred }]) => [src.includes('crest'), blurred]).sort()).toEqual([[false, true], [false, true], [true, false]]);
    expect(page.svg.match(/base64,BLUR/g)).toHaveLength(2);
    expect(page.svg.match(/base64,FACE/g)).toHaveLength(1);
  });

  it('stands a thing by its icon, somebody by their letters, and nobody known by a question', () => {
    const wall = wallAt();
    const bare = { attrs: {}, status: 'confirmed', picture: null };
    wall.state.scene = { ...SCENE, entities: { ...SCENE.entities, who: { id: 'who', type: 'person', label: 'Unknown person', ...bare }, van: { id: 'van', type: 'vehicle', label: 'White van', ...bare } } };
    const cards = cardsOfDrawing(wall, { ...DRAWING, cards: [at('radko', 0), at('who', 200), at('van', 400)] });
    expect([...cards.values()].map(({ letters, icon }) => [letters, Boolean(icon)])).toEqual([['RV', false], ['?', false], ['', true]]);
  });

  it('never shows a theory that was dropped as a live one', async () => {
    const wall = wallAt();
    const theory = (state) => {
      wall.state.spec.people.free = [{ id: 'n1', kind: 'theory', text: 'It was the van', x: 0, y: 0, state }];
      return wallPicture({ wall, drawing: DRAWING, read, known: new Map() });
    };
    expect((await theory()).svg).toMatch(/>Theory</);
    const dropped = (await theory('dropped')).svg;
    expect(dropped).toContain('Theory, dropped');
    expect(dropped).toMatch(/line-through[^>]*>It was/);
  });

  it('says how a unit ended under its name, once it has', () => {
    const under = (day) => cardsOfDrawing(wallAt(day), DRAWING).get('bde').under;
    expect(under('2016-09-03')).toBe('Disbanded');
    expect(under('2016-01-01')).not.toContain('Disbanded');
  });

  it('leaves out a picture that will not read, and reads each once', async () => {
    const known = new Map();
    const failing = vi.fn().mockRejectedValue(new Error('gone'));
    const cards = () => cardsOfDrawing(wallAt(), DRAWING);
    await readPictures('c1', cards(), { read: failing, known });
    const again = await readPictures('c1', cards(), { read: failing, known });
    expect(failing).toHaveBeenCalledTimes(3);
    expect(again.get('radko').picture).toBe(null);
  });
});

describe('what is on screen', () => {
  it('is never wider than what is drawn, and nothing when no card is in sight', () => {
    expect(onScreen(DRAWING, { x: -500, y: -500, w: 800, h: 2000 })).toEqual({ x: 0, y: 0, w: 300, h: 150 });
    expect(onScreen(DRAWING, { x: 5000, y: 0, w: 100, h: 100 })).toBe(null);
    expect(onScreen(DRAWING, null)).toBe(null);
  });
});

describe('names taken out of words', () => {
  it('takes the whole and the parts, and no word that only holds one', () => {
    const hide = hider([{ label: 'Radko Vescar', attrs: { aliases: 'Kestrel' } }, { label: 'Ann Lee', attrs: {} }]);
    expect(hide('Radko Vescar met Kestrel')).toBe('••• met •••');
    expect(hide('Vescar’s annex at Leeds')).toBe('•••’s annex at Leeds');
    expect(hide('')).toBe('');
  });
});

it('never holds what has no card on the wall, by name or by what it did', async () => {
  const beyond = {
    entities: { mila: person('mila', 'Mila Orre'), osk: { id: 'osk', type: 'place', label: 'Osk depot', attrs: {}, status: 'confirmed' } }, sources: { page: { id: 'page', type: 'proof', label: 'A roll of names', by: '@clerk' } },
    links: [{ id: 'far', type: 'associated-with', from: 'mila', to: 'radko', nature: 'schoolmate', status: 'confirmed', after: 0 }],
    statements: [{ id: 'lead', states: 'led-by', about: 'bde', joins: 'mila', when: null, status: 'confirmed', cites: ['page'], verbatim: 'Orre signs', after: 0 }, { id: 'base', states: 'based-at', about: 'bde', at: 'osk', when: null, status: 'confirmed', cites: [], after: 0 }],
  };
  const scene = { ...SCENE, beyond };
  const facts = readFacts(scene);
  const wall = { ...wallAt('2015-01-01'), facts };
  wall.state.scene = scene;
  for (const view of ['people', 'orbat', 'family']) {
    wall.state.spec.view = view;
    const page = await draw({ wall });
    expect(page.svg).toContain('41st Brigade');
    for (const said of ['Mila', 'Orre', 'Osk', 'schoolmate', 'roll of names', '@clerk', 'mila', 'page', 'far']) expect(`${page.svg.replace(/base64,\w+/g, '')} ${page.filename}`, said).not.toContain(said);
  }
});
