import { describe, expect, it } from 'vitest';
import fixture from './day.fixture.json';
import scenes from './day.scenes.json';
import { STATES, dayOf, endAt, heldAll, heldAt, historyOf, isoOf, kitAt, nameAt, placesAt, readFacts, readKnown, sightingsOf, sureness, today, treeAt, turnsOf } from './day.js';

const facts = readFacts(fixture.scene);
const sorted = (list) => [...list].sort();
const iso = (day) => (day === null ? null : isoOf(day));

describe('days', () => {
  it('reads a day and writes it back, and refuses anything else', () => {
    expect(isoOf(dayOf('2026-03-14'))).toBe('2026-03-14');
    expect(dayOf('2026-03')).toBeNull();
    expect(dayOf(null)).toBeNull();
    expect(today(new Date(2026, 11, 25, 23, 50))).toBe(dayOf('2026-12-25'));
  });

  it('reads both spellings of a confidence', () => {
    expect([sureness('certain'), sureness(2), sureness('refuted'), sureness(null)]).toEqual([3, 2, -1, 0]);
  });
});

describe('the shared reading', () => {
  it.each(fixture.held)('$states of $subject on $day', (ask) => {
    const at = heldAt(facts, ask.states, ask.subject, dayOf(ask.day));
    if (ask.held === null) return expect(at).toBeNull();
    expect(at.target).toBe(ask.target);
    if (ask.how) expect(endAt(facts, ask.subject, dayOf(ask.day)).how).toBe(ask.how);
    if (ask.rivals) expect(sorted(at.rivals.map((rival) => rival.statement ?? rival.link))).toEqual(sorted(ask.rivals));
    for (const key of ['link', 'statement', 'disputed', 'value']) if (key in ask) expect(at[key]).toBe(ask[key]);
  });

  it.each(fixture.all)('every $states of $subject on $day', (ask) => {
    const held = heldAll(facts, ask.states, ask.subject, dayOf(ask.day), ask.kind);
    expect(sorted(held.map((entry) => entry.target))).toEqual(sorted(ask.targets));
    if (ask.disputed) expect(sorted(held.filter((entry) => entry.disputed).map((entry) => entry.target))).toEqual(sorted(ask.disputed));
    if (ask.values) expect(sorted(held.map((entry) => entry.value))).toEqual(sorted(ask.values));
    if (ask.statements) expect(sorted(held.map((entry) => entry.statement))).toEqual(sorted(ask.statements));
  });

  it.each(fixture.kit)('the equipment of $subject on $day', (ask) => {
    expect(kitAt(facts, ask.subject, dayOf(ask.day))).toEqual(ask.rows.map((row) => expect.objectContaining('seenOn' in row ? { ...row, seenOn: dayOf(row.seenOn) } : row)));
  });

  it.each(fixture.places)('where $subject is on $day', (ask) => {
    expect(placesAt(facts, ask.subject, dayOf(ask.day)).map((at) => [at.value, at.target, at.disputed])).toEqual(ask.rows);
  });

  it.each(fixture.sightings)('where $subject was seen', (ask) => {
    expect(sightingsOf(facts, ask.subject).map((at) => [at.target, iso(at.day), iso(at.until), at.raw, at.disputed])).toEqual(ask.rows);
  });

  it.each(fixture.history)('$states of $subject through time', (ask) => {
    expect(historyOf(facts, ask.states, ask.subject).map((span) => [iso(span.from), iso(span.to), span.target])).toEqual(ask.spans);
  });

  it.each(fixture.children)('what $of holds on $day', (ask) => {
    expect(sorted(treeAt(facts, dayOf(ask.day)).children.get(ask.of) ?? [])).toEqual(sorted(ask.units));
  });
});

/** The keys an answer writes a day under. A kit row's `since` holds losses, and stays. */
const DAY_KEYS = new Set(['since', 'until', 'from', 'to', 'day', 'seenOn']);
/** An answer as the fixture writes it: every key, its days in words. */
function plain(value, key = '') {
  if (Array.isArray(value)) return value.map((held) => plain(held));
  if (value instanceof Map) return plain(Object.fromEntries(value));
  if (value && typeof value === 'object') return Object.fromEntries(Object.entries(value).map(([name, held]) => [name, plain(held, name)]));
  return DAY_KEYS.has(key) && typeof value === 'number' ? isoOf(value) : value;
}
const DAYLESS = { turnsOf, sightingsOf, historyOf };
/** One question of the fixture, `[what, …of whom, day]`, as `tests/test_wallday.py` asks it. */
function read(known, [what, ...of]) {
  if (DAYLESS[what]) return plain(DAYLESS[what](known, ...of));
  if (what === 'heldAll') return plain(heldAll(known, of[0], of[1], dayOf(of[2]), of[3]));
  const day = dayOf(of.pop());
  return plain({ heldAt, placesAt, endAt, kitAt, nameAt, treeAt }[what](known, ...of, day));
}

describe('whole readings, each written once and read by both', () => {
  it.each(fixture.days)('reads %s as %s', (written, day) => {
    expect(iso(dayOf(written))).toBe(day);
  });

  it.each(fixture.cases)('$why', ({ scene, reads }) => {
    const known = readFacts(scene);
    for (const row of reads) expect(read(known, row.slice(0, -1)), row.slice(0, -1).join(' ')).toStrictEqual(row.at(-1));
  });
});

/** An answer in a few words, as `tests/test_wallday.py` writes it. */
function short(at) {
  if (!at) return '';
  const words = [at.target ?? 'none', at.statement ?? at.link, at.since, at.until, at.confidence, at.value].map((word) => word ?? '-');
  return [...words, ...at.rivals.map((one) => `!${one.subject} ${one.target ?? 'None'} ${one.statement ?? one.link} ${one.confidence}`)].join(' ');
}
const LOST = ['destroyed', 'damaged', 'abandoned', 'lost'];
/** Every answer a drawn case gives, over the days on which one may change. */
function allOf(scene) {
  const known = readFacts(scene);
  const turns = turnsOf(known);
  const days = [...new Set([19700, ...turns.flatMap(({ day }) => [day - 1, day, day + 1])])].sort((a, b) => a - b);
  const asked = sorted(new Set([
    ...scene.statements.map((claim) => claim.states),
    ...scene.links.flatMap((link) => Object.keys(STATES).filter((states) => STATES[states].link === link.type)),
  ]));
  const out = {
    units: [...known.units].join(' '),
    turns: turns.map((turn) => `${turn.day} ${turn.statement} ${turn.states} ${turn.subject} ${turn.target ?? 'none'} ${turn.ends ? 'ends' : 'starts'}`),
  };
  const put = (key, lines) => { if (lines.length) out[key] = lines; };
  const through = (key, read) => {
    const said = days.map(read);
    put(key, days.map((day, at) => `${day}: ${said[at]}`).filter((_, at) => said[at] !== (at ? said[at - 1] : '')));
  };
  for (const thing of Object.keys(scene.entities)) {
    for (const states of asked) {
      if (STATES[states].one) {
        through(`${states} ${thing}`, (day) => short(heldAt(known, states, thing, day)));
        put(`history ${states} ${thing}`, historyOf(known, states, thing).map((one) => `${one.from ?? 'None'} ${one.to ?? 'None'} ${short(one)}`));
      }
      through(`every ${states} ${thing}`, (day) => heldAll(known, states, thing, day).map(short).join(', '));
    }
    put(`sightings ${thing}`, sightingsOf(known, thing).map((one) => `${one.day ?? 'None'} ${one.raw} ${short(one)}`));
    through(`places ${thing}`, (day) => placesAt(known, thing, day).map(short).join(', '));
    through(`name ${thing}`, (day) => nameAt(known, thing, day));
    through(`end ${thing}`, (day) => endAt(known, thing, day)?.how ?? '');
    through(`kit ${thing}`, (day) => kitAt(known, thing, day).map((row) => (
      [row.type, row.seen, row.seenOn, ...LOST.map((key) => row[key]), ...LOST.map((key) => row.since[key]), ...row.statements].map((word) => word ?? 'None').join(' ')
    )).join(', '));
  }
  through('chain', (day) => {
    const { parent, children } = treeAt(known, day);
    return [...[...parent].map(([unit, at]) => `${unit} ${at.target ?? 'none'}${at.loop ? ' loop' : ''}`), ...[...children].map(([unit, held]) => `${unit}: ${held.join(' ')}`)].join(', ');
  });
  return out;
}

describe('cases drawn at random, read here as the server reads them', () => {
  it.each(scenes.map((row, at) => [at, row]))('case %i', (_, { scene, reads }) => expect(allOf(scene)).toEqual(reads));
});

describe('what a day needs beside the ties', () => {
  it('names a thing as it was called then', () => {
    expect(nameAt(facts, 'b12', dayOf('2026-05-08'))).toBe('12th Brigade');
    expect(nameAt(facts, 'b12', dayOf('2026-05-09'))).toBe('Guards Brigade');
  });

  it('keeps proposals apart from the answers', () => {
    expect(facts.waiting.links.map((link) => link.id)).toEqual(['l11']);
    expect(facts.waiting.statements.map((claim) => claim.id)).toEqual(['s14']);
  });

  it('leaves a unit that would stand above itself without a parent', () => {
    const loop = readFacts({ links: [{ id: 'a', type: 'part-of', from: 'x', to: 'y' }, { id: 'b', type: 'part-of', from: 'y', to: 'x' }] });
    const { parent } = treeAt(loop, 0);
    expect([parent.get('x'), parent.get('y')].filter((at) => at.loop)).toHaveLength(1);
  });

  it('lists the dated turns in order, an interval ending the day after its last', () => {
    const turns = turnsOf(facts, new Set(['b41']));
    expect(turns.map((turn) => [isoOf(turn.day), turn.statement, turn.ends])).toEqual([
      ['2026-06-06', 's3', false],
      ['2026-07-01', 's4', false],
      ['2026-08-01', 's4', true],
    ]);
  });

  it('names what speaks against a tie, and who it is about', () => {
    const [, tilda] = heldAll(facts, 'parent-of', 'josse', 0).sort((a, b) => (a.target > b.target ? 1 : -1));
    expect(tilda.rivals).toEqual([{ subject: 'luc', target: 'tilda', statement: 's19', link: null, confidence: 2 }]);
  });

  it('knows where every kind of statement keeps its other end', () => {
    expect(Object.values(STATES).every((rule) => ['joins', 'at', 'value'].includes(rule.target))).toBe(true);
  });

  it('dates a wedding by its couple, its place on the wall or not', () => {
    const entities = Object.fromEntries(['anton', 'lena'].map((id) => [id, { id, label: id }]));
    const wed = { id: 'wed', states: 'partner-of', about: 'anton', joins: 'lena', at: 'chapel', value: 'married', when: { raw: '1955-04-30', start: '1955-04-30', end: null } };
    const read = readFacts({ entities, links: [], statements: [wed] });
    for (const [one, other] of [['anton', 'lena'], ['lena', 'anton']]) expect(heldAll(read, 'partner-of', one, dayOf('1960-01-01'))).toMatchObject([{ target: other, since: dayOf('1955-04-30') }]);
    expect(placesAt(read, 'anton', dayOf('1960-01-01'))).toEqual([]);
    expect(turnsOf(read)).toMatchObject([{ statement: 'wed', subject: 'anton', target: 'lena' }]);
  });
});

describe('what the case says of a thing with others that have no card', () => {
  const known = readKnown(facts);
  const may = dayOf('2026-05-10');

  it('decides, and adds nothing to draw', () => {
    expect(facts.scene).toBe(fixture.scene);
    const alone = readFacts({ ...fixture.scene, beyond: undefined });
    expect([sorted(facts.units), facts.waiting]).toEqual([sorted(alone.units), alone.waiting]);
    expect(turnsOf(facts)).toEqual(turnsOf(alone));
    expect(heldAt(alone, 'led-by', 'bn21', may).target).toBe('ilka');
    expect(heldAt(facts, 'led-by', 'bn21', may).target).toBe('tarn');
    // nor a name, nor anything of what is only out there
    expect(nameAt(facts, 'tarn', may)).toBe('');
    expect(heldAt(facts, 'led-by', 'b30', may)).toBeNull();
  });

  it('is read by name for a card, each answer the same', () => {
    expect(nameAt(known, 'tarn', may)).toBe('Vale Tarn');
    for (const ask of fixture.held.filter(({ subject }) => facts.scene.entities[subject])) expect(heldAt(known, ask.states, ask.subject, dayOf(ask.day))?.target).toBe(heldAt(facts, ask.states, ask.subject, dayOf(ask.day))?.target);
    // what somebody on the wall leads out there is theirs to say
    expect(heldAt(known, 'led-by', 'b30', may).target).toBe('ilka');
    expect(known.scene.statements.map((claim) => claim.id)).toEqual(expect.arrayContaining(['s57', 's92']));
    expect(new Set(known.scene.statements.map((claim) => claim.id)).size).toBe(known.scene.statements.length);
  });

  it('is the wall itself where nothing is', () => {
    const alone = readFacts({ ...fixture.scene, beyond: { entities: {}, links: [], statements: [], sources: {} } });
    expect(readKnown(alone)).toBe(alone);
    expect(readKnown(readFacts(null)).scene).toBeNull();
  });
});
