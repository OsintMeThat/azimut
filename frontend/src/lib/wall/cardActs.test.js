import { beforeEach, describe, expect, it, vi } from 'vitest';

const api = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn(), put: vi.fn(), del: vi.fn() }));
vi.mock('../api.js', () => ({ api }));
const { addContrary, addPictures, addSource, change, correct, countKit, dropPicture, dropSource, endUnit, holdOne, join, keep, refuse, remove, reread } = await import('./cardActs.js');
const { readFacts } = await import('./day.js');
const { tieOf } = await import('./cardFacts.js');

const row = (id, states, about, more) => ({ id, states, about, joins: null, at: null, value: null, when: null, cites: [], contradicts: [], status: 'confirmed', confidence: null, count: null, condition: null, ...more });
const SCENE = {
  entities: Object.fromEntries([['bde', 'organization', '41st Brigade'], ['army', 'organization', 'Orsenian Army'], ['radko', 'person', 'Radko Vescar'], ['ilen', 'person', 'Ilen Corin'], ['kiln', 'place', 'Kiln crossing'], ['tank', 'equipment-type', 'T-90M']]
    .map(([id, type, label]) => [id, { id, type, label, attrs: {}, status: 'confirmed' }])),
  links: [
    { id: 'leads', type: 'leads', from: 'radko', to: 'bde', confidence: 2, nature: 'acting', status: 'confirmed' },
    { id: 'home', type: 'based-at', from: 'ilen', to: 'kiln', confidence: null, nature: 'home', status: 'confirmed' },
    { id: 'knows', type: 'associated-with', from: 'ilen', to: 'radko', confidence: null, nature: 'brother of', status: 'confirmed' },
    { id: 'part', type: 'part-of', from: 'bde', to: 'army', confidence: 3, nature: null, status: 'confirmed' },
  ],
  statements: [
    row('led', 'led-by', 'bde', { joins: 'radko', value: 'acting', when: { raw: '2026-03-14', start: '2026-03-14', end: null }, cites: ['post'], confidence: 'probable' }),
    row('under', 'part-of', 'bde', { joins: 'army', when: { raw: '2026-05-03', start: null, end: '2026-05-03' } }),
    row('one', 'seen-at', 'ilen', { at: 'kiln', confidence: 'possible' }), row('two', 'seen-at', 'ilen', { at: 'kiln' }),
    row('lost', 'equipped-with', 'bde', { joins: 'tank', count: 3, condition: 'destroyed' }),
  ],
  sources: {},
};

/** The store as the acts use it, each write kept as `[name, ...what it was given]`. */
function desk() {
  const facts = readFacts(SCENE);
  const done = [];
  const write = (name, answer) => (...given) => { done.push([name, ...given]); return Promise.resolve(answer); };
  const wall = {
    state: { caseId: 'c1', sel: null, scene: SCENE, spec: {} }, facts, nameOf: (id) => SCENE.entities[id]?.label ?? '', entity: (id) => SCENE.entities[id] ?? null,
    say: write('say', { id: 'made' }), tie: write('tie', { id: 'tied' }), turnTie: write('turnTie', { id: 'tied' }), untie: write('untie'), patchTie: write('patchTie'), patchClaim: write('patchClaim'),
    drop: write('drop'), addEntity: write('addEntity', { id: 'new' }), pick: write('pick'), together: (label, go) => { done.push(['together', label]); return go(wall); },
    act: async (label, go) => { const { value, ...back } = await go({ case: '/api/cases/c1' }); wall.last = back; return value; },
  };
  const of = (kind, id) => tieOf(facts, kind, id);
  return { wall, done, link: (id) => of('link', id), claim: (id) => of('statement', id), writes: () => done.filter(([name]) => name !== 'together') };
}
let held;
beforeEach(() => { held = desk(); });

describe('an undated tie given a date or a source', () => {
  it('becomes a statement with its words, its confidence and both ends, and the tie goes', async () => {
    held.wall.state.sel = { kind: 'link', id: 'leads' };
    await change(held.wall, held.link('leads'), { when: '2026-03-14' });
    expect(held.writes()).toEqual([
      ['say', { states: 'led-by', about: 'bde', joins: 'radko', value: 'acting', confidence: 'probable', when: '2026-03-14' }], ['untie', 'leads'],
    ]);
    // its card stays open, reading as it did until the scene comes back
    expect(held.wall.state.sel).toMatchObject({ kind: 'statement', id: 'made', was: { id: 'leads' } });
    expect(held.done[0]).toEqual(['together', 'Dated a tie']);
  });

  it('keeps what kind of place it was, and takes a source the same way', async () => {
    await addSource(held.wall, held.link('home'), 'post');
    expect(held.writes()[0]).toEqual(['say', { states: 'based-at', about: 'ilen', at: 'kiln', value: 'home', confidence: null, cites: ['post'] }]);
  });

  it('stays a tie while only its words or how sure it is change', async () => {
    await change(held.wall, held.link('knows'), { confidence: 1 });
    await change(held.wall, held.link('knows'), { nature: ' cousins ' });
    expect(held.writes()).toEqual([['patchTie', 'knows', { confidence: 1 }], ['patchTie', 'knows', { nature: 'cousins' }]]);
  });
});

describe('the day a tie stopped', () => {
  it('is said where it is or was one, so that every other date is kept as it was', async () => {
    await change(held.wall, held.claim('led'), { when: '2026-03-15', ends: false });
    await change(held.wall, held.claim('led'), { when: '2026-03-15', ends: true });
    await change(held.wall, held.claim('under'), { when: '2026-05-04', ends: false });
    expect(held.writes().map(([, , body]) => body)).toEqual([{ when: '2026-03-15' }, { when: '2026-03-15', ends: true }, { when: '2026-05-04', ends: false }]);
  });
});

describe('an hour somebody was seen', () => {
  const osk = { id: 'osk', type: 'place', label: 'Osk depot', attrs: { lat: 48.6, lon: 37.7 } };
  const seen = (more) => join(held.wall, { states: 'seen-at', id: 'ilen', other: osk, ...more });

  it('is on the clock of the place, asked of the app once', async () => {
    api.get.mockReset().mockResolvedValue({ name: 'Europe/Kyiv' });
    await seen({ when: '2026-03-14T09:20:00' });
    await seen({ when: '2026-07-14T09:20:00' });
    expect(held.writes().map(([, { at, when, when_zone }]) => [at, when, when_zone])).toEqual([
      ['osk', '2026-03-14T09:20:00+02:00', 'Europe/Kyiv'], ['osk', '2026-07-14T09:20:00+03:00', 'Europe/Kyiv'],
    ]);
    expect(api.get).toHaveBeenCalledTimes(1);
  });

  it('stays as it was typed when it says its own clock, is a day, or the place is on no map', async () => {
    await seen({ when: '2026-03-14T09:20:00Z' });
    await seen({ when: '2026-03-14' });
    await change(held.wall, held.claim('one'), { when: '2026-03-14T09:20:00' });
    expect(held.writes().map(([, first, second]) => second ?? { when: first.when, zone: first.when_zone })).toEqual([
      { when: '2026-03-14T09:20:00Z', zone: undefined }, { when: '2026-03-14', zone: undefined }, { when: '2026-03-14T09:20:00' },
    ]);
  });
});

describe('a statement', () => {
  it('is patched field by field, its words kept as its value', async () => {
    const tie = held.claim('led');
    await change(held.wall, tie, { confidence: 3 });
    await change(held.wall, tie, { nature: '' });
    await addSource(held.wall, tie, 'proof');
    await addSource(held.wall, tie, 'post');
    await dropSource(held.wall, tie, 'post');
    expect(held.writes()).toEqual([
      ['patchClaim', 'led', { confidence: 'certain' }], ['patchClaim', 'led', { value: null }], ['patchClaim', 'led', { cites: ['post', 'proof'] }], ['patchClaim', 'led', { cites: [] }],
    ]);
  });

  it('says who else it was, its dates and sources kept', async () => {
    await correct(held.wall, held.claim('led'), { type: 'person', label: 'Oren Falk' });
    expect(held.writes()).toEqual([['addEntity', { type: 'person', label: 'Oren Falk', attrs: {} }], ['patchClaim', 'led', { joins: ['new'] }]]);
  });

  it('leaves with the undated tie it stood in for', async () => {
    await remove(held.wall, held.claim('led'));
    expect(held.writes()).toEqual([['drop', 'led', 'Removed a tie'], ['untie', 'leads']]);
  });

  it('is kept or sent away when a program proposed it', async () => {
    await keep(held.wall, held.claim('led'));
    await refuse(held.wall, held.link('knows'));
    expect(held.writes()).toEqual([['patchClaim', 'led', { status: 'confirmed' }], ['untie', 'knows']]);
  });
});

describe('another reading of the same two', () => {
  it('turns a statement round, or gives it another verb, without its dates moving', async () => {
    await reread(held.wall, held.claim('led'), { states: 'member-of', subject: 'radko', target: 'bde', value: null });
    expect(held.writes()).toEqual([['patchClaim', 'led', { states: 'member-of', about: ['radko'], joins: ['bde'], at: [], value: null }]]);
  });

  it('says again that the day is the one it stopped, which the case drops with the verb', async () => {
    await reread(held.wall, held.claim('under'), { states: 'member-of', subject: 'bde', target: 'army', value: null });
    expect(held.writes()).toEqual([['patchClaim', 'under', { states: 'member-of', about: ['bde'], joins: ['army'], at: [], value: null, ends: true }]]);
  });

  it('files a tie again, as sure as it was', async () => {
    await reread(held.wall, held.link('leads'), { states: 'member-of', subject: 'radko', target: 'bde', value: null });
    expect(held.writes()).toEqual([
      ['tie', { type: 'member-of', from: 'radko', to: 'bde', nature: null, confidence: 2 }], ['untie', 'leads'], ['pick', 'link', 'tied'],
    ]);
  });

  it('turns one round in one act, since the case holds one between two', async () => {
    await reread(held.wall, held.link('part'), { states: 'part-of', subject: 'army', target: 'bde', value: null });
    expect(held.writes()).toEqual([['turnTie', 'part', { type: 'part-of', from: 'army', to: 'bde', nature: null, confidence: 3 }], ['pick', 'link', 'tied']]);
  });

  it('never takes away the one the case answers with', async () => {
    held.wall.tie = async () => ({ id: 'part' });
    await correct(held.wall, held.link('part'), { id: 'army', type: 'organization', label: 'Orsenian Army' });
    expect(held.writes()).toEqual([]);
  });

  it('only changes the words when that is all that is new', async () => {
    await reread(held.wall, held.link('leads'), { states: 'led-by', subject: 'bde', target: 'radko', value: null });
    expect(held.writes()).toEqual([['patchTie', 'leads', { nature: null }]]);
  });

  it('files a statement for what the case never keeps undated', async () => {
    await reread(held.wall, held.link('home'), { states: 'seen-at', subject: 'ilen', target: 'kiln' });
    expect(held.writes()[0]).toEqual(['say', { states: 'seen-at', about: 'ilen', at: 'kiln', confidence: null }]);
  });
});

describe('what says otherwise', () => {
  it('is filed over the same days, against the first', async () => {
    await addContrary(held.wall, held.claim('led'), { source: 'page', says: { other: { id: 'ilen', label: 'Ilen Corin' } } });
    expect(held.writes()).toEqual([['say', { states: 'led-by', about: 'bde', joins: 'ilen', when: '2026-03-14', cites: ['page'], confidence: null, contradicts: ['led'], targetLabel: 'Ilen Corin' }]]);
  });

  it('answers a home with a home, and an end with an end', async () => {
    await addContrary(held.wall, held.link('home'), { says: { other: { id: 'x', label: 'Mill Lane' } } });
    expect(held.writes().at(-1)[1]).toMatchObject({ states: 'based-at', at: 'x', value: 'home', contradicts: ['made'] });
    await addContrary(held.wall, held.claim('under'), { source: 'page', says: { denies: true } });
    expect(held.writes().at(-1)[1]).toMatchObject({ joins: 'army', when: '2026-05-03', ends: true, confidence: 'refuted', contradicts: ['under'] });
  });

  it('names another unit for a loss, its count with it', async () => {
    await addContrary(held.wall, held.claim('lost'), { source: 'page', says: { other: { id: 'army', label: 'Orsenian Army' } } });
    expect(held.writes()[0][1]).toMatchObject({ about: 'army', joins: 'tank', count: 3, condition: 'destroyed', aboutLabel: 'Orsenian Army' });
  });
});

describe('saying one more thing', () => {
  it('is a plain tie with no date and no source, the verb run its own way', async () => {
    await join(held.wall, { states: 'led-by', way: 'out', id: 'bde', other: { id: 'ilen', label: 'Ilen Corin' }, value: 'deputy' });
    expect(held.writes()).toEqual([['tie', { type: 'leads', from: 'ilen', to: 'bde', nature: 'deputy' }]]);
  });

  it('is a statement with either, or when the case has no undated tie for it', async () => {
    await join(held.wall, { states: 'led-by', way: 'in', id: 'ilen', other: { id: 'bde', label: '41st Brigade' }, when: '2026-05-03', ends: true });
    expect(held.writes()[0][1]).toMatchObject({ states: 'led-by', about: 'bde', joins: 'ilen', when: '2026-05-03', ends: true, cites: [] });
    await join(held.wall, { states: 'seen-at', id: 'ilen', other: { id: 'kiln', label: 'Kiln crossing' }, when: '2026-03-14T09:20', cites: ['post'] });
    expect(held.writes()[1][1]).toMatchObject({ states: 'seen-at', about: 'ilen', at: 'kiln', when: '2026-03-14T09:20', cites: ['post'] });
  });

  it('says there is none from a day on', async () => {
    await join(held.wall, { states: 'led-by', id: 'bde', other: null, when: '2026-06-06' });
    expect(held.writes()[0][1]).toMatchObject({ states: 'led-by', about: 'bde', joins: null, when: '2026-06-06' });
  });

  it('files a model nobody named yet, then its count', async () => {
    await countKit(held.wall, 'bde', { model: { type: 'equipment-type', label: 'BMP-2' }, count: 2, condition: 'destroyed', when: '2026-05-22', cites: ['proof'] });
    expect(held.writes()).toEqual([
      ['addEntity', { type: 'equipment-type', label: 'BMP-2', attrs: {} }],
      ['say', { states: 'equipped-with', about: 'bde', joins: 'new', count: 2, condition: 'destroyed', when: '2026-05-22', cites: ['proof'], targetLabel: 'BMP-2' }],
    ]);
  });

  it('ends a unit: destroyed, or into another', async () => {
    await endUnit(held.wall, 'bde', { destroyed: true, when: '2026-05-22' });
    await endUnit(held.wall, 'bde', { into: { id: 'army', label: 'Orsenian Army' }, when: '2026-05-22', cites: ['post'] });
    expect(held.writes().map(([, said]) => [said.states, said.joins, said.condition, said.cites])).toEqual([['ended', null, 'destroyed', []], ['ended', 'army', null, ['post']]]);
  });
});

describe('two sightings of which one holds', () => {
  it('rates the one over the other, and says they contradict', async () => {
    await holdOne(held.wall, held.claim('two'), held.claim('one'));
    expect(held.writes()).toEqual([['patchClaim', 'two', { confidence: 'probable' }], ['tie', { type: 'contradicts', from: 'two', to: 'one' }]]);
  });
});

describe('pictures', () => {
  const images = (...ids) => ({ images: ids.map((id) => ({ id, media_id: `m-${id}`, primary: id === 'a' })) });
  it('takes back the ones it added and no other', async () => {
    api.get.mockResolvedValue(images('a'));
    api.post.mockResolvedValue(images('a', 'b'));
    await addPictures(held.wall, 'ilen', { media: ['m-b'] });
    await held.wall.last.undo();
    expect(api.del.mock.calls).toEqual([['/api/cases/c1/entities/ilen/images/b']]);
  });

  it('puts one back on the card, in front if it was', async () => {
    api.del.mockClear();
    api.post.mockResolvedValue({ images: [{ id: 'again', media_id: 'm-a' }] });
    await dropPicture(held.wall, 'ilen', { id: 'a', media_id: 'm-a', primary: true });
    await held.wall.last.undo();
    expect(api.put).toHaveBeenCalledWith('/api/cases/c1/entities/ilen/images/again/primary');
    await held.wall.last.redo();
    expect(api.del).toHaveBeenLastCalledWith('/api/cases/c1/entities/ilen/images/again');
  });
});
