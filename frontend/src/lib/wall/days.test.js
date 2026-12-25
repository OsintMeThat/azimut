import { describe, expect, it } from 'vitest';
import { isoOf, readFacts } from './day.js';
import { around, changesOf, marksOf, shownIn, spanOf, stepsOf, ticksOf } from './days.js';
import { day, orbatCase } from './orbat.fixture.js';

const UNITS = {
  army: [null, null, 'Orsenian Army'], b41: ['army', 'brigade', '41st Brigade'], b12: ['army', 'brigade', '12th Brigade'], n1: ['b12', 'battalion', '1st Battalion'],
  other: [null, 'brigade', 'Kolm Guard'],
};
const told = (changes) => changes.map((change) => [isoOf(change.day), change.text]);

describe('the changes of an order of battle', () => {
  const sample = orbatCase(UNITS, [
    { states: 'part-of', about: 'n1', joins: 'b41', when: '2026-03-14/2026-05-31' },
    { states: 'named', about: 'b41', value: '41st Guards Brigade', when: '2026-04-01' },
    { states: 'led-by', about: 'b41', joins: 'radko', when: '2026-04-10/2026-06-01' },
    { states: 'equipped-with', about: 'n1', joins: 'ifv', count: 3, condition: 'destroyed', when: '2026-04-20' },
    { states: 'part-of', about: 'other', joins: null, when: '2026-04-21' },
    { states: 'part-of', about: 'n1', joins: 'other', when: '2026-04-22', status: 'suggested' },
  ], { orbat: { roots: ['army'] }, people: { radko: 'Radko Vescar', ifv: 'IFV' } });

  it('are told in words, each thing by the name it had that day, and say what an end gives back to', () => {
    expect(told(changesOf(sample.facts, sample.spec, 'orbat'))).toEqual([
      ['2026-03-14', '1st Battalion is part of 41st Brigade'],
      ['2026-04-01', '41st Brigade is now called 41st Guards Brigade'],
      ['2026-04-10', 'Radko Vescar leads 41st Guards Brigade'],
      ['2026-04-20', '1st Battalion lost 3 × IFV'],
      ['2026-06-01', '1st Battalion is part of 12th Brigade'],
      ['2026-06-02', 'Radko Vescar no longer leads 41st Guards Brigade'],
    ]);
  });

  it('are of what the reading shows, each its own cards', () => {
    expect([...shownIn(sample.facts, sample.spec, 'orbat')].sort()).toEqual(['army', 'b12', 'b41', 'n1']);
    expect([...shownIn(sample.facts, { ...sample.spec, view: 'people' })]).toEqual([]);
  });

  it('are stepped through without the losses, unless there is nothing else', () => {
    const changes = changesOf(sample.facts, sample.spec, 'orbat');
    expect(stepsOf(changes).map(isoOf)).not.toContain('2026-04-20');
    expect(stepsOf(changes.filter((change) => change.kind === 'loss'))).toEqual([day('2026-04-20')]);
    expect(around(stepsOf(changes), day('2026-04-05'))).toEqual({ before: day('2026-04-01'), after: day('2026-04-10') });
    expect(around([], 5)).toEqual({ before: null, after: null });
  });

  it('are those of the cards on a free wall, both ends on it', () => {
    sample.spec.people.cards = { b41: {}, radko: {} };
    expect(told(changesOf(sample.facts, sample.spec, 'people')).map(([, text]) => text)).toEqual(['41st Brigade is now called 41st Guards Brigade', 'Radko Vescar leads 41st Guards Brigade', 'Radko Vescar no longer leads 41st Guards Brigade']);
  });
});

it('tells the births, the deaths and the couples of a family', () => {
  const sample = orbatCase({}, [
    { states: 'partner-of', about: 'josse', joins: 'hedda', when: '1948-06-01/1970-02-01' },
    { states: 'parent-of', about: 'josse', joins: 'edric' },
    { states: 'led-by', about: 'josse', joins: 'hedda', when: '1950-01-01' },
  ], { people: { josse: 'Josse', hedda: 'Hedda', edric: 'Edric' } });
  Object.assign(sample.scene.entities.josse.attrs, { born: '1920', died: '1990-05' });
  Object.assign(sample.scene.entities.edric.attrs, { born: '1951-03-02' });
  sample.spec.family.roots = ['josse'];
  expect(told(changesOf(sample.facts, sample.spec, 'family'))).toEqual([
    ['1920-01-01', 'Josse is born'], ['1948-06-01', 'Josse is the partner of Hedda'], ['1951-03-02', 'Edric is born'],
    ['1970-02-02', 'Josse and Hedda are no longer together'], ['1990-05-31', 'Josse dies'],
  ]);
});

it('says when no closer than the case does: a year or a month is not its first day', () => {
  const sample = orbatCase({}, [
    { states: 'partner-of', about: 'josse', joins: 'hedda', when: '1948-06/1970' },
    { states: 'parent-of', about: 'josse', joins: 'edric' },
  ], { people: { josse: 'Josse', hedda: 'Hedda', edric: 'Edric' } });
  sample.scene.statements[0].when = { raw: '1948-06/1970', start: '1948-06-01', end: '1970-12-31', approx: true };
  Object.assign(sample.scene.entities.josse.attrs, { born: '1920', died: '1990-05-04' });
  Object.assign(sample.scene.entities.hedda.attrs, { born: '1922~' });
  sample.spec.family.roots = ['josse'];
  expect(changesOf(sample.facts, sample.spec, 'family').map(({ on, loose }) => [on, loose])).toEqual([
    ['1920', true], ['about 1922', true], ['Jun 1948', true], ['after 1970', true], ['4 May 1990', false],
  ]);
});

describe('the bar', () => {
  const at = (...days) => days.map((iso) => ({ day: day(iso), kind: 'tie', text: iso }));
  it('reaches today when the last change is near it, and stops after it when it is long past', () => {
    const today = day('2026-12-25');
    expect(isoOf(spanOf(at('2026-01-01', '2026-11-01'), today).to)).toBe('2026-12-25');
    const war = spanOf(at('1942-01-01', '1945-05-08'), today);
    expect(isoOf(war.to).slice(0, 4)).toBe('1945');
    expect(war.from).toBeLessThan(day('1942-01-01'));
    expect(spanOf(at('2027-01-01'), today).to).toBeGreaterThan(day('2027-01-01'));
  });

  it('gathers marks nobody could press apart', () => {
    const marks = marksOf(at('2026-01-01', '2026-01-02', '2026-06-01'), { from: day('2026-01-01'), to: day('2026-12-31') }, 800);
    expect(marks.map((mark) => mark.changes.length)).toEqual([2, 1]);
    expect(marks[1].x).toBeGreaterThan(300);
  });

  it.each([['2026-03-01', '2026-03-12', 900, '1 Mar'], ['2026-01-10', '2026-12-20', 900, 'Feb'], ['2024-11-01', '2026-12-20', 900, '2025'], ['1920-01-01', '2026-12-20', 900, '1930'], ['0040-01-01', '0090-12-20', 900, '50']])('writes under it what fits, from %s to %s', (from, to, width, label) => {
    const span = { from: day(from), to: day(to) };
    const ticks = ticksOf(span, width);
    expect(ticks.map((tick) => tick.label)).toContain(label);
    const xs = ticks.map((tick) => ((tick.day - span.from) / (span.to - span.from)) * width);
    for (let i = 1; i < xs.length; i++) expect(xs[i] - xs[i - 1]).toBeGreaterThan(50);
    expect(new Set(ticks.map((tick) => tick.day)).size).toBe(ticks.length);
  });
});

describe('what somebody with no card did', () => {
  const sample = orbatCase(UNITS, [
    { states: 'led-by', about: 'b41', joins: 'radko', when: '2026-04-10' },
    { states: 'based-at', about: 'b41', at: 'sarne', when: '2026-04-01' },
  ], { orbat: { roots: ['army'] }, people: { radko: 'Radko Vescar', sarne: 'Sarne barracks' } });
  const far = (id, states, more) => ({ id, label: '', states, about: 'b41', joins: null, at: null, value: null, when: { raw: '2026-06', start: '2026-06-01', end: null }, confidence: 'certain', cites: [], contradicts: [], status: 'confirmed', after: 2, ...more });
  const beyond = { entities: { oren: { label: 'Oren Falk' }, kiln: { label: 'Kiln' }, b90: { label: '90th Brigade' } }, links: [], sources: {},
    statements: [far('f1', 'led-by', { joins: 'oren' }), far('f2', 'based-at', { at: 'kiln' }), far('f3', 'ended', { joins: 'b90', when: { raw: '2026-07-01', start: '2026-07-01', end: null } })] };
  const facts = readFacts({ ...sample.scene, beyond });

  it('ends what was drawn, on its day, and names nobody', () => {
    const changes = changesOf(facts, sample.spec, 'orbat');
    expect(told(changes)).toEqual([
      ['2026-04-01', '41st Brigade is based at Sarne barracks'], ['2026-04-10', 'Radko Vescar leads 41st Brigade'],
      ['2026-06-01', 'Radko Vescar no longer leads 41st Brigade'], ['2026-06-01', '41st Brigade has left Sarne barracks'],
      ['2026-07-01', '41st Brigade was merged into another'],
    ]);
    // pressed, it opens what was drawn until then
    expect(changes[2]).toMatchObject({ on: 'Jun 2026', loose: true, statement: 's1', subject: 'b41' });
  });

  it('is not told of what the reading does not show', () => {
    sample.spec.people.cards = { b41: {} };
    expect(told(changesOf(facts, sample.spec, 'people')).map(([, text]) => text)).toEqual(['41st Brigade was merged into another']);
  });
});
