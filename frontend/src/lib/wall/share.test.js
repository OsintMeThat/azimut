import { beforeEach, describe, expect, it, vi } from 'vitest';
import { emptySpec } from './spec.js';

const post = vi.fn();
const toast = vi.fn();
const dismissToast = vi.fn();
vi.mock('../api.js', () => ({ api: { post, get: vi.fn() } }));
vi.mock('../state.svelte.js', () => ({ dismissToast, toast }));
const { answerOf, asked, bringIn, endsText, factWords, formatsFor, keepsFor, kept, keptAtFirst, leftOut, leftText, listFile, missing, putOn, sections, sizeText, undecided } = await import('./share.js');

const line = (id, state, more = {}) => ({
  id, state, kind: 'fact', title: id, text: '', why: '', unsure: false, needs: [], choices: [], pick: state === 'new' ? 'add' : null, ...more,
});
const LINES = [
  line('field:r:born', 'clash', { kind: 'field', choices: ['mine', 'theirs'] }),
  line('thing:r', 'same', { kind: 'thing', thing: 'r', unsure: true, ours: { id: 'e1', label: 'R. Vescar' } }),
  line('thing:o', 'new', { kind: 'thing', thing: 'o', title: 'Oren Falk' }),
  line('fact:s1', 'new', { needs: ['o', 'r'] }),
  line('thing:b', 'same', { kind: 'thing', thing: 'b', adds: { role: 'Colonel' }, pick: 'add', choices: ['add', 'leave'] }),
  line('fact:s2', 'same'),
];
const layout = (more = {}) => ({
  view: 'people', day: null, cards: {}, place: [], groups: [], free: [], lines: [], roots: [], loose: [], sides: {}, folds: {}, order: {}, family: [], pinned: [], beside: [], ...more,
});

describe('what a file changes', () => {
  it('is read in the order it is decided', () => {
    const found = sections(LINES);
    expect(Object.fromEntries(Object.entries(found).map(([part, held]) => [part, held.map((one) => one.id)]))).toEqual({
      unsure: ['thing:r'], clash: ['field:r:born'], fresh: ['thing:o', 'fact:s1'], more: ['thing:b'], same: ['fact:s2'],
    });
  });

  it('counts what is still to decide', () => {
    expect(undecided(LINES, {})).toBe(2);
    expect(undecided(LINES, { 'field:r:born': 'mine' })).toBe(1);
  });

  it('takes a tie out with whoever it needs', () => {
    const choices = { 'thing:o': 'leave', 'field:r:born': 'theirs' };
    const out = leftOut(LINES, choices);
    expect(out).toEqual({ o: 'Oren Falk' });
    expect(missing(LINES[3], out)).toBe('Oren Falk');
    expect(answerOf(LINES[3], choices)).toBe('add');
    // the date taken from them, and what the case lacked: the tie is left out with him
    expect(kept(LINES, choices)).toBe(2);
    expect(kept(LINES, {})).toBe(3);
  });

  it('says what backs a side', () => {
    const when = { raw: '2026-03-14', start: '2026-03-14', end: null, approx: false };
    expect(factWords({ when, confidence: 'probable', sources: ['A', 'B', 'C'] })).toBe('since 14 Mar 2026 · Probable · A, B and 1 more');
    expect(factWords({ when: null, confidence: null, sources: [] })).toBe('');
  });
});

describe('what a wall is sent as', () => {
  it('offers the formats the wall can fill', () => {
    const ids = (entities) => formatsFor({ entities }).map((one) => one.id);
    expect(ids({ a: { type: 'person' }, b: { type: 'organization' } })).toEqual(['wall', 'units', 'ties', 'gedcom', 'ftm']);
    expect(ids({ a: { type: 'vehicle' } })).toEqual(['wall', 'ties', 'ftm']);
  });

  it('asks about witnesses when a statement here was told by somebody', () => {
    const ids = (sources) => keepsFor({ sources }).map((one) => one.id);
    expect(ids({ a: { type: 'bookmark' } })).not.toContain('witnesses');
    expect(ids({ a: { type: 'bookmark' }, b: { type: 'person' } })).toContain('witnesses');
    // or in a statement of the case that is not here, whose teller the title may name
    expect(keepsFor({ sources: {} }, true).map((one) => one.id)).toContain('witnesses');
    // asked or not, their names stay until they are let out
    expect(keptAtFirst()).toEqual({ identifiers: true, homes: true, notes: true, births: true, witnesses: true, sources: false });
  });

  it('says what stays and what was given an end', () => {
    expect(leftText([{ what: 'private notes', count: 2 }, { what: 'homes', count: 1 }])).toBe('private notes (2), homes');
    expect([endsText(1), endsText(3)]).toEqual(['An end given for 1 answer the case knows has changed', 'Ends given for 3 answers the case knows have changed']);
  });

  it('says a size', () => {
    expect([sizeText(900), sizeText(20_480), sizeText(3_250_000)]).toEqual(['900 B', '20 KB', '3.1 MB']);
  });
});

describe('putting it on a wall', () => {
  it('lays theirs beside what is there, and moves nothing', () => {
    const spec = emptySpec();
    spec.people.cards = { mine: { x: 0, y: 100 }, both: { x: 300, y: 100 } };
    spec.orbat.sides = { a: 'friend' };
    putOn(spec, layout({
      cards: { both: { x: 0, y: 0 }, theirs: { x: 40, y: 20 } }, free: [{ id: 'n1', text: 'Ask', x: 0, y: 60 }],
      sides: { a: 'hostile', b: 'hostile' }, roots: ['b'], family: ['c'],
    }));
    expect(spec.people.cards.mine).toEqual({ x: 0, y: 100 });
    expect(spec.people.cards.both).toEqual({ x: 300, y: 100 });
    expect(spec.people.cards.theirs.x).toBeGreaterThan(490);
    expect(spec.people.cards.theirs.y).toBe(120);
    expect(spec.people.free[0].x).toBeGreaterThan(490);
    expect(spec.orbat.sides).toEqual({ a: 'friend', b: 'hostile' });
    expect([spec.orbat.roots, spec.family.roots]).toEqual([['b'], ['c']]);
  });

  it('leaves an arrangement as it was sent on a bare wall', () => {
    const spec = emptySpec();
    putOn(spec, layout({ cards: { a: { x: 5, y: 6 } } }));
    expect(spec.people.cards).toEqual({ a: { x: 5, y: 6 } });
  });
});

describe('a pasted list', () => {
  it('goes as a file the server knows by its first words', async () => {
    const lines = [{ label: '41st Brigade', type: 'organization', attrs: { echelon: 'brigade' }, under: null }];
    const file = listFile(lines, true);
    expect(file.name).toBe('Pasted list');
    const text = await file.text();
    expect(text.startsWith('{"format":"azimut-list"')).toBe(true);
    expect(JSON.parse(text)).toEqual({ format: 'azimut-list', family: true, lines });
  });
});

describe('bringing it in', () => {
  beforeEach(() => { post.mockReset(); toast.mockReset(); dismissToast.mockReset(); });
  const answers = { reading: { kind: 'units' }, matches: { r: null }, choices: { x: 'mine' }, digest: 'd1', sender: 'North desk' };
  const file = new File(['x'], 'a.csv');

  /** The store as `bringIn` uses it: one step of Undo gathered from its acts. */
  function store(spec = emptySpec()) {
    const steps = [];
    return {
      steps, day: 20_000, state: { caseId: 'c1', name: 'North', spec },
      together(_label, go) { return go(this); },
      act: async (_label, go) => { const done = await go({ walls: '/api/cases/c1/walls' }); steps.push(done); return done.value; },
      edit: async (_label, change) => change(spec),
    };
  }

  it('sends the file with every answer, and arranges what came', async () => {
    post.mockImplementation(async (path) => (path.endsWith('/bring')
      ? { layout: layout({ view: 'orbat', roots: ['e1'], day: '2026-03-20' }), receipt: { made: ['e1'] }, counts: {}, skipped: [] } : {}));
    const wall = store();
    await bringIn(wall, file, answers, 'a.csv');
    const [path, form] = post.mock.calls[0];
    expect(path).toBe('/api/cases/c1/walls/bring');
    expect(form.get('file').name).toBe('a.csv');
    expect(JSON.parse(form.get('asked'))).toEqual({ kind: 'units', matches: { r: null }, sender: 'North desk', digest: 'd1', choices: { x: 'mine' } });
    expect(wall.state.spec).toMatchObject({ view: 'orbat', day: '2026-03-20', orbat: { roots: ['e1'] } });
  });

  it('is taken back with its receipt, and brought again with what that answered', async () => {
    const answered = {
      bring: { layout: layout(), receipt: { made: ['e1'] }, counts: {}, skipped: [] },
      undo: { trash: 'g1', links: [{ id: 'l1' }], kept: 1 },
      redo: { receipt: { made: ['e1'], images: [1] } },
    };
    post.mockImplementation(async (path) => answered[path.split('/').at(-1)]);
    const wall = store();
    await bringIn(wall, file, answers, 'a.csv');
    const [step] = wall.steps;
    await step.undo();
    expect(post).toHaveBeenLastCalledWith('/api/cases/c1/walls/bring/undo', { receipt: { made: ['e1'] } });
    expect(toast).toHaveBeenCalledWith(expect.stringContaining('changed here since'), 'warn');
    await step.redo();
    const [path, form] = post.mock.calls.at(-1);
    expect(path).toBe('/api/cases/c1/walls/bring/redo');
    expect(JSON.parse(form.get('asked'))).toMatchObject({ kind: 'units', receipt: { made: ['e1'] }, trash: 'g1', links: [{ id: 'l1' }] });
    await step.undo();
    expect(post).toHaveBeenLastCalledWith('/api/cases/c1/walls/bring/undo', { receipt: { made: ['e1'], images: [1] } });
  });

  it('says what runs when taking it back takes a moment, and stops saying it', async () => {
    vi.useFakeTimers();
    try {
      toast.mockReturnValue(7);
      const landed = { layout: layout(), receipt: { made: ['e1'] }, counts: {}, skipped: [] };
      post.mockImplementation(async (path) => (path.endsWith('/bring') ? landed : { trash: null, links: [], kept: 0, receipt: {} }));
      const wall = store();
      await bringIn(wall, file, answers, 'a.csv');
      const [step] = wall.steps;
      await step.undo(); // at once: nothing to say
      await vi.advanceTimersByTimeAsync(5000);
      expect(toast).not.toHaveBeenCalled();
      post.mockImplementation(() => new Promise((resolve) => setTimeout(() => resolve({ receipt: {} }), 5000)));
      const again = step.redo();
      await vi.advanceTimersByTimeAsync(1000);
      expect(toast).toHaveBeenCalledWith('Bringing a.csv in again…', 'info', 0);
      expect(dismissToast).not.toHaveBeenCalled();
      await vi.advanceTimersByTimeAsync(5000);
      await again;
      expect(dismissToast).toHaveBeenCalledWith(7);
      post.mockImplementation(() => new Promise((_, reject) => setTimeout(() => reject(new Error('gone')), 5000)));
      const failed = expect(step.undo()).rejects.toThrow('gone');
      await vi.advanceTimersByTimeAsync(5000);
      await failed;
      expect(toast).toHaveBeenLastCalledWith('Taking a.csv back out…', 'info', 0);
      expect(dismissToast).toHaveBeenCalledTimes(2);
    } finally {
      vi.useRealTimers();
    }
  });

  it('gives a card with no place of its own one by its ties', async () => {
    const person = (id, label) => ({ id, type: 'person', label, attrs: {} });
    const scene = { entities: { a: person('a', 'Ilse Corvane'), b: person('b', 'Oona Velt') }, links: [], statements: [], sources: {}, outside: {} };
    post.mockImplementation(async (path) => (path.endsWith('/scene') ? scene : { layout: layout({ place: ['a', 'b'] }), receipt: {}, counts: {}, skipped: [] }));
    const wall = store();
    await bringIn(wall, file, answers, 'a.csv');
    const { a, b } = wall.state.spec.people.cards;
    expect([a.x, a.y]).not.toEqual([b.x, b.y]);
  });

  it('asks nothing of a reading with no sender given', () => {
    expect(JSON.parse(asked({ reading: {}, matches: {}, choices: {}, digest: '', sender: '' }))).toEqual({ matches: {} });
  });
});
