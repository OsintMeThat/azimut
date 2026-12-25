import { describe, expect, it } from 'vitest';
import { dayOf, readFacts } from './day.js';
import { coreOf } from './peopleCards.js';
import { along, curve, detours, lanes, linesOf, pastYears, rim, seats, seenWords, tiesAt, weighed, wordRoom } from './peopleTies.js';
import { emptySpec } from './spec.js';

const entity = (id, type, label) => [id, { id, type, label, attrs: {}, status: 'confirmed' }];
const scene = (over = {}) => ({
  entities: Object.fromEntries([entity('radko', 'person', 'Radko Vescar'), entity('ilen', 'person', 'Ilen Vescar'), entity('luc', 'person', 'Luc Ammery'),
    entity('b41', 'organization', '41st Brigade'), entity('b12', 'organization', '12th Brigade'), entity('sarne', 'place', 'Sarne barracks'), entity('ifv', 'equipment-type', 'Tracked carrier')]),
  links: [], statements: [], ...over,
});
const onWall = (ids, more = {}) => {
  const spec = emptySpec();
  for (const id of ids) spec.people.cards[id] = { x: 0, y: 0 };
  Object.assign(spec.people, more);
  return spec;
};
const claim = (id, states, about, target, more = {}) => ({ id, states, about, joins: target, at: null, value: null, when: null, confidence: null, cites: [], contradicts: [], status: 'confirmed', label: '', ...more });
const when = (start, end = null) => ({ raw: start, start, end, approx: false });
const drawn = (over, spec, day = '2026-03-20', more = {}) => tiesAt({ facts: readFacts(scene(over)), spec, day: dayOf(day), ...more });
const short = (ties) => ties.map((tie) => `${tie.from} ${tie.words} ${tie.to}`);

describe('the ties drawn on a day', () => {
  it('keeps those whose two ends are on the wall, in words', () => {
    const links = [
      { id: 'l1', type: 'associated-with', from: 'radko', to: 'ilen', nature: 'brother of', confidence: 3 },
      { id: 'l2', type: 'leads', from: 'radko', to: 'b41', confidence: 2 },
      { id: 'l3', type: 'leads', from: 'luc', to: 'b12' },
      { id: 'l4', type: 'cites', from: 'radko', to: 'ilen' },
    ];
    expect(short(drawn({ links }, onWall(['radko', 'ilen', 'b41'])))).toEqual(['radko brother of ilen', 'radko leads b41']);
  });

  it('draws a dated tie only on the days it holds, and it takes the place of the undated one', () => {
    const links = [{ id: 'l1', type: 'leads', from: 'ilen', to: 'b41' }];
    const statements = [claim('s1', 'led-by', 'b41', 'radko', { when: when('2026-03-10', '2026-03-31') })];
    const spec = onWall(['radko', 'ilen', 'b41']);
    expect(short(drawn({ links, statements }, spec, '2026-03-01'))).toEqual(['ilen leads b41']);
    expect(short(drawn({ links, statements }, spec, '2026-03-20'))).toEqual(['radko leads b41']);
    expect(short(drawn({ links, statements }, spec, '2026-04-20', { show: { past: false } }))).toEqual(['ilen leads b41']);
  });

  it('draws what ended faint, with its years, until Past ties is off', () => {
    const statements = [claim('s1', 'partner-of', 'ilen', 'luc', { value: 'married', when: when('2009-05-01', '2018-02-01') }), claim('s2', 'member-of', 'luc', 'b41', { when: when('2025-01-01', '2025-06-01') })];
    const spec = onWall(['luc', 'ilen', 'b41']);
    const ties = drawn({ statements }, spec);
    expect(ties.map((tie) => [tie.words, tie.past])).toEqual([['married to, 2009 to 2018', true], ['member of, 1 Jan 2025 to 1 Jun 2025', true]]);
    expect(drawn({ statements }, spec, '2026-03-20', { show: { past: false } })).toEqual([]);
    expect(drawn({ statements }, spec, '2026-03-20', { show: { past: false }, picked: 's1' })).toHaveLength(1);
    expect(short(drawn({ statements }, spec, '2010-01-01'))).toEqual(['ilen married to luc']);
    expect(pastYears(null, dayOf('2018-02-01'))).toBe('until 2018');
    // another took its place in 2012, which is all the case says
    expect(pastYears(dayOf('2009-01-01'), dayOf('2011-12-31'), '2009', dayOf('2012-01-01'))).toBe('2009 to 2012');
    expect(pastYears(null, dayOf('2011-12-31'), '', dayOf('2012-01-01'))).toBe('until 2012');
    expect(pastYears(dayOf('2012-01-01'), dayOf('2012-12-31'), '2012')).toBe('2012');
  });

  it('ends one that another took the place of, and says nothing of one that holds again', () => {
    const statements = [claim('s1', 'part-of', 'b12', 'b41', { when: when('2014-01-01') }), claim('s2', 'part-of', 'b12', 'b9', { when: when('2020-01-01') }),
      claim('s3', 'member-of', 'luc', 'b41', { when: when('2010-01-01', '2012-01-01') }), claim('s4', 'member-of', 'luc', 'b41', { when: when('2020-01-01') })];
    const entities = Object.fromEntries([entity('b9', 'organization', '9th Brigade'), entity('b12', 'organization', '12th Brigade'), entity('b41', 'organization', '41st Brigade'), entity('luc', 'person', 'Luc Ammery')]);
    expect(drawn({ statements, entities }, onWall(['b9', 'b12', 'b41', 'luc'])).map((tie) => [tie.from, tie.words, tie.to, tie.past])).toEqual([
      ['b12', 'part of', 'b9', false], ['luc', 'member of', 'b41', false], ['b12', 'part of, 2014 to 2020', 'b41', true],
    ]);
  });

  it('says where somebody lives, works and was seen, each its own way', () => {
    const links = [{ id: 'l1', type: 'based-at', from: 'luc', to: 'sarne', nature: 'work' }];
    const seen = (id, raw) => claim(id, 'seen-at', 'radko', null, { at: 'sarne', when: { raw, start: raw.slice(0, 10), end: raw.slice(0, 10), approx: false } });
    const statements = [claim('s1', 'based-at', 'ilen', null, { at: 'sarne', value: 'home', when: when('2020-01-01') }), seen('v1', '2025-11-14T19:40:00Z'), seen('v2', '2025-11-02')];
    const spec = onWall(['luc', 'radko', 'ilen', 'sarne']);
    const ties = drawn({ links, statements }, spec);
    expect(short(ties)).toEqual(['luc works at sarne', 'ilen lives at sarne', 'radko seen 14 Nov 2025, 19:40, 2 times sarne']);
    expect(ties.at(-1)).toMatchObject({ seen: true, past: true, id: 'v1' });
    // a sighting says nothing of the days before it
    expect(short(drawn({ links, statements }, spec, '2025-11-01'))).toEqual(['luc works at sarne', 'ilen lives at sarne']);
  });

  it('says a year as a year, and never the first of January nobody gave', () => {
    const statements = [claim('s1', 'led-by', 'b41', 'radko', { when: when('2012') })];
    statements[0].when.start = '2012-01-01';
    expect(short(drawn({ statements }, onWall(['radko', 'b41']), '2026-03-20', { show: { dates: true } }))).toEqual(['radko leads, since 2012 b41']);
    expect(seenWords({ day: dayOf('2012-03-01'), raw: '2012-03' })).toBe('seen Mar 2012');
  });

  it('adds since when once everything is asked for', () => {
    const statements = [claim('s1', 'member-of', 'luc', 'b41', { value: 'accountant', when: when('2025-01-01') })];
    expect(short(drawn({ statements }, onWall(['luc', 'b41']), '2026-03-20', { show: { dates: true } }))).toEqual(['luc accountant at, since 1 Jan 2025 b41']);
  });

  it('strikes what is ruled out, marks what is disputed, and sets a proposal apart', () => {
    const links = [{ id: 'l1', type: 'associated-with', from: 'luc', to: 'radko', confidence: -1 }, { id: 'l2', type: 'owns', from: 'ilen', to: 'b12', status: 'suggested' }];
    const statements = [claim('s1', 'led-by', 'b41', 'radko', { when: when('2026-03-01') }), claim('s2', 'led-by', 'b41', 'ilen', { when: when('2026-03-01') })];
    const spec = onWall(['luc', 'radko', 'ilen', 'b12', 'b41']);
    const ties = Object.fromEntries(drawn({ links, statements }, spec).map((tie) => [tie.id, tie]));
    expect(ties.l1.confidence).toBe(-1);
    expect(ties.l2.waiting).toBe(true);
    expect([ties.s1.disputed, ties.s2.disputed]).toEqual([true, true]);
    expect(drawn({ links, statements }, spec, '2026-03-20', { show: { waiting: false, sure: [-1] } }).map((tie) => tie.id)).toEqual(['s1', 's2']);
  });

  it('says once what a unit has of a model, and what it lost', () => {
    const statements = [claim('k1', 'equipped-with', 'b41', 'ifv', { count: 31, when: when('2026-02-01') }), claim('k2', 'equipped-with', 'b41', 'ifv', { count: 2, condition: 'destroyed', when: when('2026-03-01') })];
    expect(short(drawn({ statements }, onWall(['b41', 'ifv'])))).toEqual(['b41 lost 2 of 31 ifv']);
    expect(short(drawn({ statements }, onWall(['b41', 'ifv']), '2026-02-10'))).toEqual(['b41 has 31 ifv']);
  });

  it('adds the lines of the wall itself, and leaves out what was hidden here', () => {
    const links = [{ id: 'l1', type: 'leads', from: 'radko', to: 'b41' }];
    const spec = onWall(['radko', 'b41'], {
      hidden: ['l1'],
      free: [{ id: 't1', kind: 'theory', text: 'He knew', x: 0, y: 0 }],
      lines: [{ id: 'w1', from: 'radko', to: 't1', text: '', side: 1 }, { id: 'w2', from: 'gone', to: 't1', text: '', side: 1 }],
    });
    expect(short(drawn({ links }, spec))).toEqual(['radko speaks for t1']);
    expect(weighed('t1', spec.people.lines)).toEqual({ pro: 2, con: 0 });
  });
});

describe('the curve of a tie', () => {
  const a = { x: 0, y: 0, w: 100, h: 60, round: false };
  const b = { x: 400, y: 0, w: 100, h: 60, round: false };
  it('leaves and lands on the edges of the cards', () => {
    const route = curve(a, b);
    expect(route.p.x).toBeGreaterThan(100);
    expect(route.q.x).toBeLessThan(400);
    expect(along(route, 0)).toEqual(route.p);
    expect(rim({ x: 0, y: 0, w: 92, h: 92, round: true }, { x: 500, y: 46 }, 0)).toEqual({ x: 92, y: 46 });
  });
  it('ends under the name of a place, never through it', () => {
    const place = coreOf({ x: 0, y: 0, w: 130, h: 74, shape: 'place', entity: { label: '8 Tannery Lane' } });
    expect(place.name.y).toBeGreaterThan(30);
    // from under it, the name is in the way of the mark
    expect(rim(place, { x: 65, y: 400 }).y).toBeGreaterThanOrEqual(74);
    // from the side and from above, the line reaches the mark itself
    expect(rim(place, { x: 65, y: -400 }).y).toBeGreaterThan(-10);
    expect(rim(place, { x: 400, y: place.y + place.h / 2 }).x).toBeLessThan(place.x + place.w + 6);
  });
  it('writes long words on two lines, broken after a comma sooner than elsewhere', () => {
    expect(linesOf('brother of')).toEqual(['brother of']);
    expect(linesOf('seen 14 Nov 2025, 19:40')).toEqual(['seen 14 Nov 2025,', '19:40']);
    expect(linesOf('owes a good deal of money to')).toEqual(['owes a good', 'deal of money to']);
    expect(linesOf('Bundesverwaltungsgericht')).toEqual(['Bundesverwaltungsgericht']);
  });
  it('takes the room of its words, and more for how sure it is', () => {
    const room = (words, more = {}) => wordRoom({ words, confidence: 0, waiting: false, ...more });
    expect(room('leads').w).toBeLessThan(room('leads', { confidence: 3 }).w);
    expect(room('leads', { confidence: 3 }).w).toBeLessThan(room('leads', { waiting: true }).w);
    expect(room('seen 14 Nov 2025, 19:40').h).toBeGreaterThan(room('leads').h);
  });
  it('sits where it hides least when no seat is clear', () => {
    const route = { key: 'r', ...curve(a, { ...b, x: 170 }) };
    const boxes = [a, { ...b, x: 170 }];
    const at = along(route, seats([route], boxes, () => ({ w: 120, h: 22 })).get('r'));
    const over = (box) => Math.max(0, Math.min(at.x + 60, box.x + box.w) - Math.max(at.x - 60, box.x));
    // between the two, over a little of each, never over the whole of one
    expect(Math.max(...boxes.map(over))).toBeLessThan(40);
  });
  it('spreads several ties between the same two cards, whichever way each reads', () => {
    const at = lanes([{ key: '1', from: 'a', to: 'b' }, { key: '2', from: 'b', to: 'a' }, { key: '3', from: 'a', to: 'c' }]);
    expect([at.get('1'), at.get('2'), at.get('3')]).toEqual([-0.5, -0.5, 0]);
    expect(curve(a, b, -0.5).c.y).not.toBe(curve(b, a, -0.5).c.y);
  });
  it('moves the words off a card they would cover', () => {
    const route = { key: 'r', ...curve(a, b) };
    expect(seats([route], [a, b], () => ({ w: 60, h: 22 })).get('r')).toBe(0.5);
    expect(seats([route], [a, b, { x: 215, y: 0, w: 70, h: 60 }], () => ({ w: 60, h: 22 })).get('r')).not.toBe(0.5);
  });
  it('puts words over other words sooner than over a card, whose words they would seem to be', () => {
    const [one, two] = [{ key: '1', ...curve(a, b) }, { key: '2', ...curve(a, b) }];
    // one free spot along the line, and two ties that want it
    const wall = [{ x: 100, y: -40, w: 160, h: 140 }, { x: 330, y: -40, w: 70, h: 140 }];
    const at = seats([one, two], wall, () => ({ w: 60, h: 22 }));
    expect(at.get('1')).toBe(at.get('2'));
    expect(along(one, at.get('1')).x).toBeGreaterThan(290 - 1);
  });
  it('seats first the words that have one place to go, and slides the others along their line', () => {
    const long = { key: 'long', wide: 60, ...curve(a, b) };
    const middle = along(long, 0.5);
    // a short tie that crosses it half way, between two cards that leave its words one spot
    const [over, under] = [{ x: middle.x - 40, y: middle.y - 84, w: 80, h: 70 }, { x: middle.x - 40, y: middle.y + 14, w: 80, h: 70 }];
    const short = { key: 'short', wide: 120, ...curve(over, under) };
    const at = seats([long, short], [a, b, over, under], (route) => ({ w: route.wide, h: 22 }));
    const [one, two] = [along(long, at.get('long')), along(short, at.get('short'))];
    expect(at.get('short')).toBe(0.5);
    expect(Math.abs(one.x - two.x) >= 90 || Math.abs(one.y - two.y) >= 22).toBe(true);
  });
  it('goes round a card that stands between the two, and nowhere else', () => {
    const boxes = new Map([a, b, { x: 215, y: -20, w: 70, h: 100 }].map((box, i) => [`c${i}`, { ...box, id: `c${i}` }]));
    const ties = [{ key: 'long', from: 'c0', to: 'c1' }, { key: 'near', from: 'c0', to: 'c2' }];
    const laneOf = lanes(ties);
    const aside = detours(ties, boxes, laneOf);
    expect([...aside.keys()]).toEqual(['long']);
    const route = curve(a, b, aside.get('long'));
    for (let i = 0; i <= 50; i += 1) {
      const at = along(route, i / 50);
      expect(at.x > 215 && at.x < 285 && at.y > -20 && at.y < 80).toBe(false);
    }
  });
  it('leaves a line straight when no way round is worth it', () => {
    const boxes = new Map([a, { ...b, x: 170 }, { x: 105, y: -400, w: 60, h: 900 }].map((box, i) => [`c${i}`, { ...box, id: `c${i}` }]));
    expect(detours([{ key: 'k', from: 'c0', to: 'c1' }], boxes, new Map()).size).toBe(0);
  });
});

it('ends a tie somebody with no card took the place of, and draws nothing to them', () => {
  const beyond = { entities: { mila: { label: 'Mila Orre' } }, links: [], sources: {}, statements: [{ ...claim('far', 'led-by', 'b41', 'mila', { when: when('2026-03-15') }), after: 1 }] };
  const statements = [claim('s1', 'led-by', 'b41', 'radko', { when: when('2026-02-01') })];
  const spec = onWall(['radko', 'b41']);
  expect(short(drawn({ statements }, spec))).toEqual(['radko leads b41']);
  expect(short(drawn({ statements, beyond }, spec, '2026-03-14'))).toEqual(['radko leads b41']);
  expect(drawn({ statements, beyond }, spec).map((tie) => [tie.from, tie.words, tie.to, tie.past])).toEqual([['radko', 'leads, 1 Feb 2026 to 14 Mar 2026', 'b41', true]]);
});
