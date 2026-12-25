import { describe, expect, it } from 'vitest';
import fixture from './day.fixture.json';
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
