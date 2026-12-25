import { describe, expect, it } from 'vitest';
import fixture from './day.fixture.json';
import { dayOf, readFacts, readKnown } from './day.js';
import { GAP_KINDS, gapsOf } from './gaps.js';

const scene = (extra = {}) => ({ entities: {}, links: [], statements: [], sources: {}, ...extra });
const org = (id, label, attrs = {}) => [id, { id, type: 'organization', label, attrs, status: 'confirmed' }];
const claim = (id, states, about, more) => ({ id, states, about, joins: null, at: null, value: null, when: null, cites: [], contradicts: [], status: 'confirmed', ...more });
const texts = (gaps, kind) => gaps.filter((gap) => gap.kind === kind).map((gap) => gap.text);
const DAY = dayOf('2026-03-20');

describe('what the wall does not know', () => {
  it('says both answers when two disagree, once, and opens the one drawn', () => {
    const gaps = gapsOf(readKnown(readFacts(fixture.scene)), DAY);
    expect(texts(gaps, 'disputed')).toContain('5th Battalion is part of 12th Brigade, or 5th Battalion is part of 41st Brigade');
    expect(gaps.filter((gap) => gap.text.startsWith('5th Battalion is part of 12th Brigade, or'))).toHaveLength(1);
    expect(gaps[0]).toMatchObject({ kind: 'disputed', pick: { kind: expect.stringMatching(/link|statement/) } });
  });

  it('names a unit with no known leader or base, the largest first, and a whole army only for its leader', () => {
    const facts = readFacts(scene({
      entities: Object.fromEntries([org('bn', '3rd Battalion', { echelon: 'battalion' }), org('bde', '41st Brigade', { echelon: 'brigade' }), org('army', 'Orsenian Army'), org('firm', 'Halven Freight'),
        ['oren', { id: 'oren', type: 'person', label: 'Oren Falk', attrs: {}, status: 'confirmed' }]]),
      links: [{ id: 'a', type: 'part-of', from: 'bde', to: 'army', status: 'confirmed' }, { id: 'b', type: 'leads', from: 'oren', to: 'bn', status: 'confirmed' }],
    }));
    expect(texts(gapsOf(facts, DAY), 'unknown')).toEqual(['41st Brigade has no known leader or base', '3rd Battalion has no known base', 'Orsenian Army has no known leader']);
  });

  it('says since when there is none', () => {
    const gaps = texts(gapsOf(readKnown(readFacts(fixture.scene)), dayOf('2026-06-10')), 'unknown');
    expect(gaps).toEqual(expect.arrayContaining(['41st Brigade has no known leader since 6 Jun 2026']));
    const facts = readFacts(scene({ entities: Object.fromEntries([org('army', 'Orsenian Army'), org('bde', '41st Brigade')]), links: [{ id: 'a', type: 'part-of', from: 'bde', to: 'army', status: 'confirmed' }],
      statements: [claim('s1', 'led-by', 'army', { when: { raw: '2012', start: '2012-01-01', end: null } })] }));
    expect(texts(gapsOf(facts, DAY), 'unknown')).toContain('Orsenian Army has no known leader since 2012');
  });

  it('asks to settle only what disagrees, and puts it first', () => {
    expect(GAP_KINDS.map(({ kind, settle = false }) => [kind, settle])).toEqual([['disputed', true], ['apart', true], ['ring', true], ['undated', false], ['unknown', false], ['unnamed', false], ['source', false]]);
  });

  it('says once that units end up under themselves, on the days they do', () => {
    const rows = (when) => scene({
      entities: Object.fromEntries(['a', 'b', 'c', 'd'].map((id) => org(id, id.toUpperCase()))),
      links: [{ id: 'l1', type: 'part-of', from: 'a', to: 'b', status: 'confirmed' }, { id: 'l2', type: 'part-of', from: 'd', to: 'a', status: 'confirmed' }],
      statements: [claim('s1', 'part-of', 'b', { joins: 'c', when: { start: '2026-01-01' } }), claim('s2', 'part-of', 'c', { joins: 'a', when: { start: when } })],
    });
    const gaps = gapsOf(readFacts(rows('2026-02-01')), DAY).filter((gap) => gap.kind === 'ring');
    expect(gaps).toHaveLength(1);
    expect(gaps[0].text).toMatch(/^([ABC]) ends up under itself, through [ABC] and [ABC]$/);
    expect(gaps[0].pick.id).toMatch(/^(l1|s1|s2)$/);
    expect(texts(gapsOf(readFacts(rows('2026-04-01')), DAY), 'ring')).toEqual([]);
  });

  it('lists a count nobody dated and what rests on nothing', () => {
    const facts = readFacts(scene({
      entities: Object.fromEntries([org('bde', '41st Brigade'), ['fb', { id: 'fb', type: 'equipment-type', label: 'Flatbed', attrs: {}, status: 'confirmed' }]]),
      statements: [claim('one', 'equipped-with', 'bde', { joins: 'fb', count: 2, condition: 'destroyed', cites: ['s'] }), claim('two', 'equipped-with', 'bde', { joins: 'fb', when: { start: '2026-03-14' } })],
      sources: { s: { id: 's', by: 'Tamsin' } },
    }));
    const gaps = gapsOf(facts, DAY);
    expect(texts(gaps, 'undated')).toEqual(['41st Brigade lost 2 × Flatbed']);
    expect(texts(gaps, 'source')).toEqual(['41st Brigade has Flatbed']);
  });

  it('says what a place is to somebody, dated or not', () => {
    const who = ['ilen', { id: 'ilen', type: 'person', label: 'Ilen Corin', attrs: {}, status: 'confirmed' }];
    const quay = ['quay', { id: 'quay', type: 'place', label: '14 Quay Street', attrs: {}, status: 'confirmed' }];
    const facts = readFacts(scene({ entities: Object.fromEntries([who, quay]), links: [{ id: 'a', type: 'based-at', from: 'ilen', to: 'quay', nature: 'home', status: 'confirmed' }] }));
    expect(texts(gapsOf(facts, DAY), 'source')).toEqual(['Ilen Corin lives at 14 Quay Street']);
  });

  it('counts a source that was deleted as none', () => {
    const rows = { entities: Object.fromEntries([org('a', 'A'), org('b', 'B')]), statements: [claim('s1', 'part-of', 'a', { joins: 'b', cites: ['gone'] })] };
    expect(texts(gapsOf(readFacts(scene(rows)), DAY), 'source')).toEqual(['A is part of B']);
    expect(texts(gapsOf(readFacts(scene({ ...rows, sources: { gone: { id: 'gone' } } })), DAY), 'source')).toEqual([]);
  });

  it('says when a source denies what nobody rated, and lets a rating settle it', () => {
    const facts = (confidence) => readFacts(scene({
      entities: Object.fromEntries([org('a', 'A'), org('b', 'B')]), sources: { s: { id: 's' } },
      statements: [claim('s1', 'part-of', 'a', { joins: 'b', cites: ['s'], confidence }), claim('s2', 'part-of', 'a', { joins: 'b', cites: ['s'], confidence: 'refuted', contradicts: ['s1'] })],
    }));
    expect(texts(gapsOf(facts(null), DAY), 'disputed')).toEqual(['A is part of B, and a source denies it']);
    expect(texts(gapsOf(facts('probable'), DAY), 'disputed')).toEqual([]);
  });

  it('names two sightings too far apart until somebody says nobody can tell', () => {
    const facts = readFacts(scene({
      entities: Object.fromEntries([['ilen', { id: 'ilen', type: 'person', label: 'Ilen Corin', attrs: {}, status: 'confirmed' }],
        ['a', { id: 'a', type: 'place', label: 'Kiln crossing', attrs: {}, point: { lat: 48, lon: 37 } }], ['b', { id: 'b', type: 'place', label: 'Osk depot', attrs: {}, point: { lat: 48.33, lon: 37 } }]]),
      statements: [claim('one', 'seen-at', 'ilen', { at: 'a', when: { raw: '2026-03-14T09:10', start: '2026-03-14', end: null } }), claim('two', 'seen-at', 'ilen', { at: 'b', when: { raw: '2026-03-14T09:22', start: '2026-03-14', end: null } })],
    }));
    const gaps = gapsOf(facts, DAY);
    expect(gaps[0]).toMatchObject({ kind: 'apart', text: 'Ilen Corin, twelve minutes and 37 km apart', pick: { kind: 'apart', id: 'one two' }, at: 'ilen' });
    // a sighting is of its day, and what it rests on is asked for ever after
    expect(texts(gaps, 'source')).toHaveLength(2);
    expect(texts(gapsOf(facts, DAY, { told: ['one two'] }), 'apart')).toEqual([]);
    expect(texts(gapsOf(facts, dayOf('2026-03-13')), 'apart')).toEqual([]);
  });

  it('asks who somebody unknown is', () => {
    const who = (id, label) => [id, { id, type: 'person', label, attrs: {}, status: 'confirmed' }];
    const facts = readFacts(scene({ entities: Object.fromEntries([who('x', 'Unknown person'), who('y', 'Ilen Corin')]) }));
    expect(gapsOf(facts, DAY)).toEqual([{ key: 'unnamed:x', kind: 'unnamed', text: 'Who is Unknown person?', pick: { kind: 'entity', id: 'x' }, at: 'x' }]);
  });

  it('has nothing to say of an empty wall, nor of what waits or is ruled out', () => {
    expect(gapsOf(readFacts(scene()), DAY)).toEqual([]);
    const facts = readFacts(scene({
      entities: Object.fromEntries([org('a', 'A'), org('b', 'B')]),
      statements: [claim('s1', 'member-of', 'a', { joins: 'b', status: 'suggested' }), claim('s2', 'member-of', 'a', { joins: 'b', confidence: 'refuted' })],
    }));
    expect(gapsOf(facts, DAY)).toEqual([]);
  });
});

describe('gaps with things that have no card', () => {
  const wall = (beyond, more = {}) => {
    const entities = Object.fromEntries([org('bde', '41st Brigade', { echelon: 'brigade' }), ['radko', { id: 'radko', type: 'person', label: 'Radko Vescar', attrs: {}, status: 'confirmed' }]]);
    const known = readKnown(readFacts(scene({ entities, beyond: { entities: {}, links: [], statements: [], sources: {}, ...beyond }, ...more })));
    return (options) => gapsOf(known, DAY, { on: (id) => Boolean(entities[id]), ...options });
  };
  const person = (id, label) => [id, { id, type: 'person', label, attrs: {}, status: 'confirmed' }];
  const place = (id, lat) => [id, { id, type: 'place', label: id, attrs: {}, point: { lat, lon: 37 }, status: 'confirmed' }];

  it('says no leader and no base only where the case names none', () => {
    const named = wall({ entities: Object.fromEntries([person('oren', 'Oren Falk'), place('sarne', 48)]), links: [{ id: 'a', type: 'leads', from: 'oren', to: 'bde', status: 'confirmed', after: 0 }],
      statements: [claim('b', 'based-at', 'bde', { at: 'sarne', cites: ['p'], after: 0 })] });
    expect(named()).toEqual([]);
    expect(texts(wall({})(), 'unknown')).toEqual(['41st Brigade has no known leader or base']);
    // and nothing at all of it when not everything was read
    expect(texts(wall({})({ whole: false }), 'unknown')).toEqual([]);
  });

  it('compares two sightings with neither place on the wall', () => {
    const seen = (id, at, hour) => claim(id, 'seen-at', 'radko', { at, when: { raw: `2026-03-14T${hour}`, start: '2026-03-14', end: null }, cites: ['p'], after: 0 });
    const gaps = wall({ entities: Object.fromEntries([place('kiln', 48), place('osk', 49)]), statements: [seen('one', 'kiln', '10:00'), seen('two', 'osk', '10:20')] })();
    expect(gaps.filter((gap) => gap.kind === 'apart')).toMatchObject([{ text: expect.stringMatching(/^Radko Vescar, /), at: 'radko' }]);
  });

  it('is only ever about what is on the wall', () => {
    const far = wall({ entities: Object.fromEntries([org('far', '90th Brigade', { echelon: 'brigade' }), ['who', { id: 'who', type: 'person', label: 'Unknown 3', attrs: { unknown: true }, status: 'confirmed' }]]),
      statements: [claim('a', 'member-of', 'radko', { joins: 'far', after: 0 }), claim('b', 'equipped-with', 'far', { joins: 'ifv', count: 3, after: 0 }), claim('c', 'member-of', 'who', { joins: 'bde', after: 0 })] });
    expect(far().map((gap) => gap.text)).toEqual(['41st Brigade has no known leader or base']);
  });
});
