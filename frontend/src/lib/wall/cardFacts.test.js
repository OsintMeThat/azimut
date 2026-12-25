import { describe, expect, it } from 'vitest';
import fixture from './day.fixture.json';
import { dayOf, readFacts } from './day.js';
import {
  countsOf, dateText, dayWords, endOf, endsOnly, handsText, historyOfThing, leadOf, lossWords, rowsOf, ruledOutOf, sameLosses, seenOf, sightRows, spanOf, spanText,
  spanWords, standsFor, startWords, tieOf, waitingOf, whenText,
} from './cardFacts.js';

const facts = readFacts(fixture.scene);
const at = (iso) => dayOf(iso);
const brief = (rows) => rows.map((row) => `${row.states ?? row.type} ${row.way} ${row.other}`);

describe('the ties of what is picked', () => {
  it('reads a unit from both ends, at the day', () => {
    expect(brief(rowsOf(facts, 'b41', at('2026-03-20')))).toEqual(
      expect.arrayContaining(['part-of out army', 'part-of in bn3', 'led-by out radko', 'based-at out sarne'])
    );
    expect(brief(rowsOf(facts, 'b41', at('2026-03-01')))).not.toContain('part-of in bn3');
    expect(brief(rowsOf(facts, 'b12', at('2026-03-01')))).toContain('part-of in bn3');
  });

  it('keeps the answer that there is none', () => {
    const row = rowsOf(facts, 'b41', at('2026-06-10')).find((one) => one.states === 'led-by');
    expect(row).toMatchObject({ other: null, kind: 'statement', id: 's3' });
  });

  it('says what a person leads and belongs to, and stops when it stops', () => {
    expect(brief(rowsOf(facts, 'radko', at('2026-03-20')))).toEqual(expect.arrayContaining(['led-by in b41', 'member-of out army', 'partner-of out oren']));
    expect(brief(rowsOf(facts, 'radko', at('2026-06-10')))).not.toContain('led-by in b41');
    expect(brief(rowsOf(facts, 'oren', at('2026-04-10')))).toContain('member-of out b41');
  });

  it('says what stands on a base', () => {
    expect(brief(rowsOf(facts, 'sarne', at('2026-03-20'))).sort()).toEqual(['based-at in b41', 'based-at in bn3', 'based-at in pavel']);
  });

  it('shows a tie with no statement of its own, once', () => {
    const scene = { ...fixture.scene, links: [...fixture.scene.links, { id: 'x1', type: 'appears-in', from: 'radko', to: 'video', confidence: 2, status: 'confirmed' }] };
    const rows = rowsOf(readFacts(scene), 'radko', at('2026-03-20')).filter((row) => row.type === 'appears-in');
    expect(rows).toEqual([expect.objectContaining({ id: 'x1', way: 'out', other: 'video', states: null })]);
  });

  it('keeps what is ruled out and what waits apart', () => {
    expect(ruledOutOf(facts, 'oren').map((tie) => tie.id)).toEqual(['l8']);
    expect(ruledOutOf(facts, 'ilse').map((tie) => tie.id)).toEqual(['s17']);
    expect(waitingOf(facts, 'b12').map((tie) => tie.id)).toEqual(['s14']);
  });
});

describe('where it is, and where it was seen', () => {
  const places = (id, day) => rowsOf(facts, id, at(day)).filter((row) => row.states === 'based-at').map((row) => `${leadOf(row).lead} ${row.other}`);

  it('reads a home, a base and the workplaces each as what they are, from either end', () => {
    expect(places('pavel', '2024-06-01')).toEqual(['Lives at quay', 'Works at yard', 'Works at press']);
    expect(places('pavel', '2026-01-10')).toEqual(['Lives at mill', 'Based at sarne', 'Works at yard']);
    expect(places('owlgate', '2026-01-10')).toEqual(['Based at press', 'Has a site at yard']);
    expect(places('quay', '2024-06-01')).toEqual(['Home of pavel']);
    expect(places('yard', '2026-01-10').sort()).toEqual(['Site of owlgate', 'Workplace of pavel']);
  });

  it('lists each sighting once, the last first, and never as a tie', () => {
    const seen = seenOf(facts, 'pavel');
    expect(seen.map((row) => row.id)).toEqual(['s36', 's35', 's37', 's38']);
    expect(seen[0]).toMatchObject({ who: 'pavel', place: 'sarne', when: '2026-03-14T09:22', disputed: true });
    expect(seenOf(facts, 'kolm').map((row) => row.who)).toEqual(['pavel']);
    expect(rowsOf(facts, 'pavel', at('2026-03-14')).some((row) => row.states === 'seen-at')).toBe(false);
  });

  it('adds the proofs with a place and a day, but not one a sighting rests on', () => {
    const scene = { ...fixture.scene, statements: fixture.scene.statements.map((row) => (row.id === 's35' ? { ...row, cites: ['p1'] } : row)) };
    const proof = (id, more) => ({ id, label: id, seen: true, when: '2026-03-20', places: [{ id: 'x', label: 'Kiln crossing' }], ...more });
    const rows = sightRows(readFacts(scene), 'pavel', [proof('p1'), proof('p2'), proof('p3', { seen: false }), proof('p4', { when: null }), proof('p5', { places: [] })]);
    expect(rows.map((row) => row.key)).toEqual(['p2 x', 's36', 's35', 's37', 's38']);
    expect(rows[0]).toMatchObject({ label: 'Kiln crossing', proof: { id: 'p2' } });
  });
});

describe('what already answers', () => {
  it('is the one of that day, a home apart from a base', () => {
    expect(standsFor(facts, 'led-by', 'b41', at('2026-03-20')).held).toMatchObject({ target: 'radko' });
    expect(standsFor(facts, 'based-at', 'pavel', at('2026-01-10'), 'home').held).toMatchObject({ target: 'mill' });
    expect(standsFor(facts, 'based-at', 'pavel', at('2026-01-10')).held).toMatchObject({ target: 'sarne' });
    // several workplaces never stand in each other's way, nor two people somebody knows
    expect(standsFor(facts, 'based-at', 'pavel', at('2026-01-10'), 'work')).toBe(null);
    expect(standsFor(facts, 'member-of', 'radko', at('2026-01-10'))).toBe(null);
  });

  it('is known without holding that day, or not known at all', () => {
    expect(standsFor(facts, 'led-by', 'b8', at('2026-01-10'))).toEqual({ held: null });
    expect(standsFor(facts, 'led-by', 'bn3', at('2026-01-10'))).toBe(null);
  });
});

describe('how a unit ended', () => {
  it('says how, and into what', () => {
    expect(endOf(facts, 'bn7', at('2026-05-21'))).toBe(null);
    expect(endOf(facts, 'bn7', at('2026-05-22'))).toMatchObject({ words: 'Destroyed', target: null, statement: 's23' });
    expect(endOf(facts, 'bn8', at('2026-06-10'))).toMatchObject({ words: 'Merged into', target: 'bn5' });
    expect(endOf(facts, 'owlgate', at('2026-06-10'))).toMatchObject({ words: 'Closed' });
    expect(endOf(facts, 'bn7', at('2026-05-22')).on).toBe('22 May 2026');
  });
});

describe('its history', () => {
  it('is dated lines, the oldest first, and none for what always held', () => {
    expect(historyOfThing(facts, 'bn3').map((line) => [spanText(line.from, line.to), line.states, line.other])).toEqual([
      ['1 Feb 2026 to 13 Mar 2026', 'based-at', 'kolm'],
      ['since 14 Mar 2026', 'part-of', 'b41'],
      ['since 14 Mar 2026', 'based-at', 'sarne'],
    ]);
  });

  it('reads a command from the person who held it', () => {
    expect(historyOfThing(facts, 'oren').map((line) => `${line.states} ${line.way} ${line.other} ${spanText(line.from, line.to)}`)).toEqual([
      'led-by in b9 since 1 Mar 2026',
      'member-of out b41 1 Apr 2026 to 30 Apr 2026',
      'led-by in b41 1 Jul 2026 to 31 Jul 2026',
    ]);
  });

  it('says a day only where the case knows one', () => {
    const claim = (id, joins, raw, start) => ({ id, states: 'led-by', about: 'bde', joins, at: null, value: null, when: { raw, start, end: null }, confidence: null, cites: [], contradicts: [], status: 'confirmed' });
    const entities = Object.fromEntries([['bde', 'organization'], ['a', 'person'], ['b', 'person'], ['c', 'person']].map(([id, type]) => [id, { id, type, label: id, attrs: {}, status: 'confirmed' }]));
    const led = readFacts({ entities, links: [], sources: {}, statements: [claim('s1', 'a', '2009', '2009-01-01'), claim('s2', 'b', '2012-03~', '2012-03-01'), claim('s3', 'c', '2014-05-06', '2014-05-06')] });
    // the one before a month nobody knows the day of held until that month, and no further
    expect(historyOfThing(led, 'bde').map((line) => [line.on, line.until])).toEqual([['2009', 'about Mar 2012'], ['about Mar 2012', '5 May 2014'], ['6 May 2014', '']]);
  });

  it('names a new name', () => {
    expect(historyOfThing(facts, 'b12')).toEqual([expect.objectContaining({ states: 'named', value: 'Guards Brigade', other: null })]);
  });
});

describe('a loss reported twice', () => {
  const same = (...asked) => sameLosses(facts, ...asked).map((tie) => tie.id);

  it('is one of that model within a week, the nearest first', () => {
    expect(same('bn3', 'ifv', 'destroyed', '2026-05-25')).toEqual(['s10', 's12']);
    expect(same('bn3', 'ifv', 'damaged', '2026-05')).toEqual(['s10', 's12']);
    expect(same('bn3', 'ifv', 'destroyed', '2026-04-20')).toEqual([]);
  });

  it('is never a count, one ruled out, or one of another day than none', () => {
    expect(same('bn3', 'ifv', null, '2026-05-22')).toEqual([]);
    expect(same('bn3', 'tank', 'destroyed', '2026-05-22')).toEqual([]);
    expect(same('bn6', 'tank', 'destroyed', null)).toEqual(['s52']);
  });

  it('reads in a few words', () => {
    expect(lossWords({ count: 3, condition: 'destroyed', when: '2026-05-22' }, 'T-90M')).toBe('3 × T-90M destroyed, 22 May 2026');
    expect(lossWords({ condition: 'damaged' }, 'T-90M')).toBe('Some × T-90M damaged, no date');
  });
});

describe('one tie', () => {
  it('reads the same whichever way the case keeps it', () => {
    expect(tieOf(facts, 'link', 'l4')).toMatchObject({ states: 'led-by', subject: 'b41', target: 'radko', confidence: 3, when: null });
    expect(tieOf(facts, 'statement', 's4')).toMatchObject({ states: 'led-by', subject: 'b41', target: 'oren', confidence: 1 });
    expect(tieOf(facts, 'link', 'gone')).toBe(null);
  });

  it('knows what contradicts it, whichever of the two said so', () => {
    expect(tieOf(facts, 'statement', 's1').against).toEqual(['s2']);
    expect(tieOf(facts, 'statement', 's2').against).toEqual(['s1']);
  });

  it('counts a model, one statement at a time', () => {
    expect(countsOf(facts, 'bn3', 'ifv').map((tie) => [tie.count, tie.condition])).toEqual([[22, null], [2, 'destroyed'], [null, 'destroyed'], [3, 'damaged']]);
  });

  it('puts words of its own where they read', () => {
    expect(leadOf({ states: 'associated-with', way: 'out', nature: 'brother of' })).toEqual({ lead: 'Brother of', after: '' });
    expect(leadOf({ states: 'associated-with', way: 'out', nature: 'cousins' })).toEqual({ lead: 'Tied to', after: 'cousins' });
    expect(leadOf({ states: 'led-by', way: 'in' })).toEqual({ lead: 'Leads', after: '' });
  });
});

describe('where it comes from', () => {
  const by = (...names) => names.map((name, id) => ({ id, by: name }));
  it('counts two by the same hand once, and says so', () => {
    expect(handsText(by('Orsenian Gazette', '@orsenian gazette'))).toBe('Both from Orsenian Gazette, counted once');
    expect(handsText(by('Tamsin', 'Register'))).toBe('2 different origins');
    expect(handsText(by('Gazette', 'Gazette', 'Register'))).toBe('2 different origins, 2 from Gazette counted once');
    expect(handsText(by(null, null))).toBe('2 sources, no author given');
    expect(handsText(by('Tamsin', null))).toBe('2 sources, one with no author');
    expect(handsText(by('Tamsin'))).toBe('');
  });

  it('counts a witness as their own hand', () => {
    const rosa = { id: 'rosa', type: 'person', label: 'Rosa Kemper', by: null };
    expect(handsText([rosa, ...by('Tamsin')])).toBe('2 different origins');
    expect(handsText([rosa, ...by('rosa kemper')])).toBe('Both from Rosa Kemper, counted once');
  });
});

describe('days in words', () => {
  it('writes a year or a month as the case knows it, never as its first day', () => {
    expect([dayWords('2012', at('2012-01-01')), dayWords('2012-03', at('2012-03-01')), dayWords('2012?', at('2012-01-01')), dayWords('2012-01-01', at('2012-01-01'))]).toEqual(['2012', 'Mar 2012', 'about 2012', '1 Jan 2012']);
    expect(dayWords('2009/2012', at('2012-12-31'), { ends: true })).toBe('2012');
    const span = (raw, start, end = null) => spanWords({ raw, start, end });
    expect([span('2012', '2012-01-01'), span('2009/2012', '2009-01-01', '2012-12-31'), span('2012', '2012-01-01', '2012-12-31'), span('2012-03-04', '2012-03-04', '2012-03-04'), span('2012', null, '2012-12-31'), spanWords(null)])
      .toEqual(['since 2012', '2009 to 2012', 'in 2012', 'on 4 Mar 2012', 'until 2012', '']);
    // a day that comes from no date of these is that day
    expect(startWords(facts, at('2026-03-14'), [])).toBe('14 Mar 2026');
  });

  it('says since, until, between and some time in', () => {
    expect(dateText('2026-03-14')).toBe('since 14 Mar 2026');
    expect(dateText('2026-03')).toBe('since some time in Mar 2026');
    expect(dateText('2026-03-01~')).toBe('since about 1 Mar 2026');
    expect(dateText('2026-05-03', { ends: true })).toBe('until 3 May 2026');
    expect(dateText('2026-03-14/2026-05-03')).toBe('14 Mar 2026 to 3 May 2026');
    expect(dateText('')).toBe('');
  });

  it('says of one moment its day and its hour', () => {
    expect(dateText('2026-03-14', { once: true })).toBe('on 14 Mar 2026');
    expect(dateText('2026-03', { once: true })).toBe('in Mar 2026');
    expect(dateText('2026-03-14T09:22', { once: true })).toBe('on 14 Mar 2026, 09:22');
    expect(dateText('2026-03-14T09:22+02:00', { once: true })).toBe('on 14 Mar 2026, 09:22 UTC+02:00');
    expect(dateText('2026-03-14/2026-03-16', { once: true })).toBe('between 14 Mar 2026 and 16 Mar 2026');
  });

  it('reads a statement by the date it was given', () => {
    expect(whenText({ raw: '2026-05-03', start: null, end: '2026-05-03' })).toBe('until 3 May 2026');
    expect(whenText({ start: '2026-03-14', end: '2026-03-14' }, { on: true })).toBe('on 14 Mar 2026');
    expect(whenText(null)).toBe('');
    expect([endsOnly({ start: null, end: '2026-05-03' }), endsOnly({ start: '2026-05-03', end: null }), endsOnly(null)]).toEqual([true, false, false]);
  });

  it('gives a month all its days', () => {
    expect(spanOf('2026-02')).toEqual([at('2026-02-01'), at('2026-02-28')]);
    expect(spanOf('2026')).toEqual([at('2026-01-01'), at('2026-12-31')]);
    expect(spanOf('2026-03-14/2026-05')).toEqual([at('2026-03-14'), at('2026-05-31')]);
    expect(spanOf('')).toBe(null);
    expect(spanOf('0050')).toEqual([at('0050-01-01'), at('0050-12-31')]);
  });
});
