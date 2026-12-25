import { describe, expect, it, vi } from 'vitest';
import { dayOf, readFacts } from './day.js';
import { cardsOfDrawing, onScreen, readPictures, wallPicture, wholeOf } from './picture.js';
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
  const wall = { facts, day: dayOf(day), nameOf: (id) => wall.state.scene.entities[id]?.label ?? '', state: { caseId: 'c1', title: 'Harbour ring', spec, scene: SCENE } };
  return wall;
}
const read = vi.fn(async (src, { blurred }) => `data:image/jpeg;base64,${blurred ? 'BLUR' : 'FACE'}`);
/** The case, asked what the page may say (`engine/wallhidden.py`): these words covered, and this not to be drawn. */
const answering = (words = [], held = {}) => vi.fn(async (_path, body) => ({
  words: body.words.map((text) => words.reduce((said, word) => said.replaceAll(word, '•••'), text)), places: [], ties: [], shared: [], photos: [], ...held,
}));
const NAMES = ['Radko Vescar', 'Ilen Corin', 'Vescar', 'Kestrel', 'Ilen'];
const draw = (more) => wallPicture({ wall: wallAt(), drawing: DRAWING, read, known: new Map(), ask: answering(NAMES), ...more });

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
    const ask = answering(NAMES);
    const page = await draw({ names: false, title: 'The Vescar ring', ask });
    const [path, body] = ask.mock.calls[0];
    expect(path).toBe('/api/cases/c1/walls/hide');
    expect(body).toMatchObject({ names: true, homes: false, cards: ['radko', 'ilen', 'bde'] });
    for (const said of ['Radko', 'Vescar', 'Kestrel', 'Ilen', 'Corin']) expect(`${page.svg} ${page.filename} ${page.title}`).not.toContain(said);
    expect(page.svg).toContain('41st Brigade');
    expect(page.svg).toContain('Names hidden');
  });

  it('asks for every word it writes, and writes none the case did not answer', async () => {
    const wall = wallAt();
    wall.state.spec.view = 'orbat';
    wall.state.scene = { ...SCENE, entities: { ...SCENE.entities, radko: person('radko', 'Radko Vescar', { attrs: { role: 'Colonel' } }) }, links: [{ id: 'l', type: 'leads', from: 'radko', to: 'bde', confidence: 2, nature: null, status: 'confirmed' }], statements: [] };
    wall.facts = readFacts(wall.state.scene);
    const drawing = { ...DRAWING, zones: [{ ...DRAWING.zones[0], under: 'Since March' }], cards: [at('bde', 400, { kind: 'unit', w: 280, h: 92 }), at('n1', 0), at('gone', 200, { kind: 'person', name: 'Their parents' })] };
    const ask = answering();
    await draw({ wall, drawing, names: false, title: 'Ring', ask });
    expect(ask.mock.calls[0][1].words).toEqual(expect.arrayContaining(['Around Vescar', 'Since March', 'seen with Kestrel', 'Ask Ilen about the kiln', '41st Brigade', 'Colonel', 'Their parents', 'Ring']));
    const page = await draw({ wall, drawing, names: false, title: 'Ring', ask: async () => ({ words: [], places: [], ties: [], shared: [], photos: [] }) });
    for (const said of ['Vescar', 'March', 'Kestrel', 'kiln', '41st', 'Colonel', 'parents', 'Ring']) expect(`${page.svg.split('</style>').at(-1)} ${page.filename} ${page.title}`, said).not.toContain(said);
  });

  it('draws nothing when the case cannot be asked', async () => {
    await expect(draw({ homes: false, ask: async () => { throw new Error('not running'); } })).rejects.toThrow('not running');
    const ask = answering();
    await draw({ ask });
    expect(ask).not.toHaveBeenCalled(); // nothing hidden, nothing asked
  });

  it('hides where somebody lives: the place, its position, its picture, the tie, and a note that names it', async () => {
    const wall = wallAt();
    const ask = answering(['8 Tannery Lane', '-41.6032, 62.9817'], { places: ['lane'], ties: ['h'], photos: ['ilen'] });
    const lane = { id: 'lane', type: 'place', label: '8 Tannery Lane', attrs: {}, status: 'confirmed', picture: 'images/house.png', point: { lat: -41.6032, lon: 62.9817 } };
    const scene = { ...SCENE, entities: { ...SCENE.entities, lane }, links: [...SCENE.links, { id: 'h', type: 'based-at', from: 'ilen', to: 'lane', nature: 'home', confidence: null, status: 'confirmed' }] };
    Object.assign(wall.state, { scene });
    wall.facts = readFacts(scene);
    wall.state.spec.people.free[0].text = 'Watch 8 Tannery Lane on Monday';
    const drawing = {
      ...DRAWING, box: { ...DRAWING.box, w: 860 }, cards: [...DRAWING.cards, at('lane', 720, { kind: 'place', shape: 'place', under: '-41.6032, 62.9817' })],
      edges: [...DRAWING.edges, { ...DRAWING.edges[0], id: 'h', from: 'ilen', to: 'lane', label: 'lives at' }],
    };
    read.mockClear();
    const page = await wallPicture({ wall, drawing, read, ask, known: new Map(), homes: false, title: 'Around 8 Tannery Lane' });
    // the photo in her card was taken there
    for (const said of ['Tannery', '41.60', '62.98', 'lives at', 'house.png', 'ilen.png']) expect(`${page.svg} ${page.filename} ${page.title} ${read.mock.calls}`).not.toContain(said);
    // who it is, and that they have a place, is not hidden by this switch
    expect(page.svg).toContain('Ilen');
    expect(page.svg).toContain('Homes hidden');
    expect(page.filename).toBe('Around 3 Sep 2016 Homes hidden');
    expect((await wallPicture({ wall, drawing, read, ask, known: new Map(), names: false, homes: false, faces: false })).filename).toBe('Harbour ring 3 Sep 2016 Names, homes and faces hidden');
    // shown when nothing is hidden, so that the switch is what hides it
    const whole = (await wallPicture({ wall, drawing, read, known: new Map() })).svg;
    for (const said of ['Tannery', '-41.60', 'lives at']) expect(whole).toContain(said);
  });

  it('leaves a base on the page, without who lives at it', async () => {
    const wall = wallAt();
    const place = (id, label) => ({ id, type: 'place', label, attrs: {}, status: 'confirmed', picture: null, point: null });
    const scene = { ...SCENE, entities: { ...SCENE.entities, osk: place('osk', 'Osk barracks'), kolm: place('kolm', 'Kolm yard') },
      links: [{ id: 'b1', type: 'based-at', from: 'bde', to: 'osk', status: 'confirmed' }, { id: 'b2', type: 'based-at', from: 'ilen', to: 'osk', status: 'confirmed' }, { id: 'b3', type: 'based-at', from: 'bde', to: 'kolm', status: 'confirmed' }] };
    Object.assign(wall.state, { scene });
    wall.facts = readFacts(scene);
    const cards = cardsOfDrawing(wall, { ...DRAWING, cards: [at('osk', 0, { under: 'Home of Ilen Corin' }), at('kolm', 200, { under: 'Base of 41st Brigade' })] }, { homes: { places: new Set(), ties: new Set(['b2']), shared: new Set(['osk']), photos: new Set() } });
    expect([...cards.values()].map(({ name, under }) => [name, under])).toEqual([['Osk barracks', ''], ['Kolm yard', 'Base of 41st Brigade']]);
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
    const hidden = await wallPicture({ wall, drawing, read, known: new Map(), names: false, faces: false, ask: answering(NAMES) });
    expect(hidden.svg).not.toContain('Radko');
    expect(read.mock.calls.map(([src, { blurred }]) => [src.includes('radko'), blurred]).filter(([lead]) => lead)).toEqual([[true, false], [true, true]]);
  });

  it('draws the crest of a force by its name, and the notes of the reading, hidden as any other', async () => {
    const wall = wallAt('2016-01-01');
    wall.state.spec.view = 'orbat';
    wall.state.spec.orbat.notes = [{ id: 'o1', on: 'bde', text: 'Ask Ilen who led it' }];
    const drawing = { ...DRAWING, zones: [{ id: 'bde', x: 0, y: 0, w: 320, h: 260, title: '41st Brigade', side: 'hostile', tint: null }], cards: [{ id: 'o1', kind: 'note', x: 16, y: 64, w: 220, h: 60, folded: false }], edges: [] };
    read.mockClear();
    const page = await wallPicture({ wall, drawing, read, known: new Map() });
    expect(page.svg).toContain('Ask Ilen who led it');
    expect(read.mock.calls.map(([src]) => src.includes('crest'))).toEqual([true]);
    expect(page.svg.match(/<image/g)).toHaveLength(1);
    expect((await wallPicture({ wall, drawing, read, known: new Map(), names: false, ask: answering(NAMES) })).svg).not.toContain('Ilen');
  });

  it('covers a home in the name of who leads a unit, names shown', async () => {
    const wall = wallAt('2016-01-01');
    wall.state.spec.view = 'orbat';
    wall.state.scene = { ...SCENE, entities: { ...SCENE.entities, man: person('man', 'Man of 8 Tannery Lane', { attrs: { role: 'Keeper' } }) }, links: [{ id: 'l', type: 'leads', from: 'man', to: 'bde', confidence: 2, nature: null, status: 'confirmed' }], statements: [] };
    wall.facts = readFacts(wall.state.scene);
    const drawing = { ...DRAWING, zones: [], edges: [], cards: [at('bde', 400, { kind: 'unit', w: 280, h: 92, under: 'Man of 8 Tannery Lane' })] };
    const ask = answering(['8 Tannery Lane']);
    const page = await wallPicture({ wall, drawing, read, known: new Map(), homes: false, ask });
    expect(ask.mock.calls[0][1].words).toContain('Man of 8 Tannery Lane');
    expect(page.svg).not.toContain('Tannery');
    expect(page.svg).toContain('>Man of •••<');
  });

  it('paints a card whose name is hidden in no colour of its own', async () => {
    const bare = (label, type = 'person') => ({ id: 'x', type, label, attrs: {}, status: 'confirmed', picture: null });
    const pageOf = async (label, { type, kind = type, more, words = [label], ...how } = {}) => {
      const wall = wallAt();
      const scene = { ...SCENE, entities: { x: bare(label, type) }, links: [], statements: [] };
      Object.assign(wall.state, { scene });
      wall.facts = readFacts(scene);
      return (await wallPicture({ wall, drawing: { ...DRAWING, zones: [], edges: [], cards: [{ ...at('x', 0, more), kind }] }, title: 'Ring', ask: answering(words), ...how })).svg;
    };
    expect(await pageOf('Radko Vescar')).not.toBe((await pageOf('Ilen Corin')).replace('Ilen Corin', 'Radko Vescar').replace('>IC<', '>RV<'));
    expect(await pageOf('Radko Vescar', { names: false })).toBe(await pageOf('Ilen Corin', { names: false }));
    // somebody the case has no name for either, and a unit named after one
    expect(await pageOf('K', { names: false, words: [] })).toBe(await pageOf('Ilen Corin', { names: false }));
    const unit = (label, word) => pageOf(label, { type: 'organization', kind: 'person', names: false, words: [word] });
    expect(await unit('Vescar Shipping', 'Vescar')).toBe(await unit('Corin Shipping', 'Corin'));
    const home = (label) => pageOf(label, { homes: false, words: [label.slice(7)] });
    expect(await home('Man of 8 Tannery Lane')).toBe(await home('Man of 3 Quay Road'));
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
    // letters say a name too
    const yard = { ...bare, id: 'yard', type: 'organization', label: 'Vescar Shipping' };
    wall.state.scene.entities.yard = yard;
    const covered = cardsOfDrawing(wall, { ...DRAWING, cards: [at('yard', 0)] }, { hide: (text) => text.replaceAll('Vescar', '•••') }).get('yard');
    expect([covered.name, covered.letters]).toEqual(['••• Shipping', '']);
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

  it('holds a tie that goes over the cards, with its words', async () => {
    const over = { ...DRAWING, edges: [...DRAWING.edges, { ...DRAWING.edges[0], id: 'r', path: 'M60 0Q300 -240 460 0', from: 'radko', to: 'bde', label: 'leads', lx: 280, ly: -120 }] };
    expect(wholeOf(DRAWING)).toEqual(DRAWING.box);
    const { x, y, w, h } = wholeOf(over);
    expect([x, w, y < -130, y > -145, y + h]).toEqual([0, 700, true, true, 150]);
    const [plain, page] = [await draw(), await draw({ drawing: over })];
    expect(page.height - plain.height).toBe(Math.round(-y));
    expect(onScreen(over, { x: 0, y: -100, w: 900, h: 200 })).toEqual({ x: 0, y: -100, w: 700, h: 200 });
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
