import { describe, expect, it } from 'vitest';
import { LOOKS } from './heat.js';
import {
  againstLine,
  againstOf,
  allButOneGroups,
  capital,
  cellLine,
  checksLine,
  clueLines,
  wideTop,
  nearLook,
  nearState,
  nearTip,
  stateOf,
  tiered,
  clueName,
  distanceWords,
  inUnits,
  coverageTip,
  creditsLine,
  holdLines,
  levelLines,
  missingLine,
  mirrorLine,
  mirrorWarns,
  nameOf,
  rankWord,
  ruledOutLines,
  weakLines,
  unloadedLines,
  spotTitle,
  tookLine,
} from './explain.js';

const CLUES = [
  { id: 'c1', kind: 'road', bearing: -20 },
  { id: 'c2', kind: 'tower', bearing: 5 },
  { id: 'c3', kind: 'worship', bearing: 12 },
  { id: 'c4', kind: 'tower', bearing: 30 },
  { id: 'c5', kind: 'tower', bearing: 40 },
  { id: 'c6', kind: 'water', side: 'right', seen: false },
];

describe('naming a clue', () => {
  it('names it by its kind', () => {
    expect(clueName(CLUES[0], CLUES)).toBe('the road');
    expect(clueName(CLUES[2], CLUES)).toBe('the place of worship');
    expect(clueName({ id: 'x', kind: 'tower' }, [])).toBe('the tower');
  });

  it('reads no label, since no clue carries one', () => {
    expect(clueName({ id: 'x', kind: 'tower', label: 'The old mill' }, [])).toBe('the tower');
  });

  it('tells apart clues of one kind by their order', () => {
    expect(clueName(CLUES[1], CLUES)).toBe('the first tower');
    expect(clueName(CLUES[3], CLUES)).toBe('the second tower');
    expect(clueName(CLUES[4], CLUES)).toBe('the third tower');
  });

  it('names a clue gone from the list by its id', () => {
    expect(nameOf('c9', CLUES)).toBe('clue c9');
    expect(nameOf('c3', CLUES)).toBe('the place of worship');
  });

  it('opens a sentence with a capital', () => {
    expect(capital('the road')).toBe('The road');
    expect(capital('')).toBe('');
  });
});

describe('ranks', () => {
  it('reads as English ordinals', () => {
    expect([1, 2, 3, 4, 11, 12, 13, 21, 22, 40, 101, 1000].map(rankWord)).toEqual([
      '1st', '2nd', '3rd', '4th', '11th', '12th', '13th', '21st', '22nd', '40th', '101st', '1,000th',
    ]);
    expect(rankWord(0)).toBe('');
    expect(rankWord(null)).toBe('');
  });
});

describe('the levels', () => {
  it('says how many places match all, then each level down', () => {
    const lines = levelLines({ of: 5, levels: [{ matched: 4, places: 340 }, { matched: 5, places: 12 }, { matched: 3, places: 2100 }] });
    expect(lines.map((line) => line.text)).toEqual(['12 places match all 5', '340 match 4', '2,100 match 3']);
  });

  it('says first when no place matches every clue', () => {
    const lines = levelLines({ of: 5, levels: [{ matched: 4, places: 1 }, { matched: 3, places: 80 }] });
    expect(lines.map((line) => line.text)).toEqual(['No place matches all 5', '1 place matches 4', '80 match 3']);
  });

  it('reads one place and one clue as such, and skips empty levels', () => {
    expect(levelLines({ of: 1, levels: [{ matched: 1, places: 1 }] }).map((line) => line.text)).toEqual(['1 place matches the clue']);
    expect(levelLines({ of: 3, levels: [{ matched: 3, places: 0 }, { matched: 2, places: 7 }] }).map((line) => line.text)).toEqual([
      'No place matches all 3',
      '7 places match 2',
    ]);
    expect(levelLines(null)).toEqual([]);
  });

  it('never says a probability', () => {
    const lines = levelLines({ of: 5, levels: [{ matched: 5, places: 12 }, { matched: 4, places: 340 }] });
    for (const line of lines) expect(line.text).not.toMatch(/%|probab|likel|chance/i);
  });
});

describe('a spot', () => {
  const spot = {
    lat: 45,
    lon: 6,
    heading: 212,
    matched: 4,
    of: 5,
    clues: [
      { id: 'c1', ok: true, at: [45.001, 6.002], distance_m: 643, azimuth: 205, origin: 'OpenStreetMap', why: 'A road 640 m away at 205°' },
      { id: 'c3', ok: false, why: '' },
    ],
    holds: [
      { id: 'c2', rank_without: 40 },
      { id: 'c1', rank_without: 2 },
      { id: 'c3', rank_without: null },
    ],
  };

  it('heads with where it faces and how many clues it matches', () => {
    expect(spotTitle(spot)).toBe('Facing 212° SW · 4 of 5');
    expect(spotTitle({ matched: 2, of: 3 })).toBe('Facing any way · 2 of 3');
    // a pattern's place faces no way: it says how close its things stand
    expect(spotTitle({ matched: 4, against: 0, of: 4, within_m: 500 })).toBe('Within 500 m · 4 of 4 found');
  });

  it('lists every clue in the search’s order, each found or not with why', () => {
    const lines = clueLines(spot, CLUES);
    expect(lines.map((line) => line.id)).toEqual(['c1', 'c2', 'c3', 'c4', 'c5', 'c6']);
    expect(lines[0]).toEqual({
      id: 'c1',
      name: 'The road',
      state: 'found',
      ok: true,
      why: 'A road 640 m away at 205°',
      origin: 'OpenStreetMap',
      at: { lat: 45.001, lon: 6.002 },
    });
    expect(lines[2]).toMatchObject({ state: 'unknown', ok: false, why: 'Not on the map that way', origin: '', at: null });
    // "none that way" said, and the map has some there
    expect(lines[5]).toMatchObject({ ok: false, why: 'There is some that way' });
  });

  it('says the distances in the analyst’s units, the one found from its exact metres', () => {
    expect(clueLines(spot, CLUES, 'metric')[0].why).toBe('A road 640 m away at 205°');
    expect(clueLines(spot, CLUES, 'imperial')[0].why).toBe('A road 0.4 mi away at 205°');
    expect(clueLines(spot, CLUES, 'nautical')[0].why).toBe('A road 0.35 NM away at 205°');
  });

  it('says what holds it up, the hardest fall first, and leaves out clues it holds without', () => {
    expect(holdLines(spot, 1, CLUES)).toEqual(['Without the place of worship, it drops out.', 'Without the first tower, it falls to 40th.']);
    expect(holdLines({ holds: [{ id: 'c1', rank_without: 3 }] }, 1, CLUES)).toEqual(['It holds without any one clue.']);
    // fifth, it must fall past tenth to be said
    expect(holdLines({ holds: [{ id: 'c1', rank_without: 10 }, { id: 'c3', rank_without: 11 }] }, 5, CLUES)).toEqual([
      'Without the place of worship, it falls to 11th.',
    ]);
    expect(holdLines({ holds: [] }, 1, CLUES)).toEqual([]);
    expect(holdLines(spot, 1, CLUES, 1)).toHaveLength(1);
  });
});

describe('the places one clue short', () => {
  it('groups them by the clue they miss, the largest group first, naming it', () => {
    const groups = allButOneGroups(
      {
        all_but_one: [
          { lat: 1, lon: 1, heading: 0, missing: 'c3' },
          { lat: 2, lon: 2, heading: 0, missing: 'c2' },
          { lat: 3, lon: 3, heading: 0, missing: 'c3' },
        ],
      },
      CLUES
    );
    expect(groups.map((group) => group.text)).toEqual([
      'Matches all but the place of worship: check that one',
      'Matches all but the first tower: check that one',
    ]);
    expect(groups[0].places.map((one) => one.index)).toEqual([0, 2]);
    expect(allButOneGroups({}, CLUES)).toEqual([]);
  });
});

describe('the other lines', () => {
  it('says the mirrored run in the engine’s words', () => {
    expect(mirrorLine({ mirror: { says: 'Mirrored, 9 places match all 5.' } })).toBe('Mirrored, 9 places match all 5.');
    expect(mirrorLine({})).toBe('');
  });

  it('says nothing of the mirror when the engine says nothing, as it does when no place matched', () => {
    const none = { of: 5, levels: [], mirror: { levels: [], says: '' } };
    expect(mirrorLine(none)).toBe('');
    expect(mirrorWarns(none)).toBe(false);
    // nothing matched anywhere, the engine's words missing: still nothing
    const bare = { of: 5, levels: [{ matched: 0, places: 4000 }], mirror: { levels: [{ matched: 0, places: 4000 }] } };
    expect(mirrorLine(bare)).toBe('');
    expect(mirrorWarns(bare)).toBe(false);
  });

  it('works the line out the engine’s way when it sent no words', () => {
    const levels = [{ matched: 5, places: 12 }, { matched: 4, places: 300 }];
    expect(mirrorLine({ of: 5, levels, mirror: { levels: [{ matched: 5, places: 9 }] } })).toBe(
      "Mirrored, 9 places match all 5: these landmarks don't tell places apart."
    );
    expect(mirrorLine({ of: 5, levels, mirror: { levels: [{ matched: 5, places: 2 }] } })).toBe('Mirrored, 2 places match all 5, against 12 as drawn.');
    expect(mirrorLine({ of: 5, levels, mirror: { levels: [{ matched: 3, places: 9 }] } })).toBe(
      'Mirrored, no place matches all 5: these landmarks tell places apart.'
    );
    expect(mirrorLine({ of: 5, levels: [{ matched: 4, places: 7 }], mirror: { levels: [{ matched: 4, places: 1 }] } })).toBe(
      'Mirrored, 1 place matches 4 of 5, against 7 as drawn.'
    );
  });

  it('warns when the mirror matches as many clues at half as many places or more, as the engine judges it', () => {
    expect(mirrorWarns({ levels: [{ matched: 5, places: 12 }], mirror: { levels: [{ matched: 5, places: 9 }] } })).toBe(true);
    expect(mirrorWarns({ levels: [{ matched: 5, places: 12 }], mirror: { levels: [{ matched: 5, places: 2 }] } })).toBe(false);
    expect(mirrorWarns({ levels: [{ matched: 5, places: 12 }], mirror: { levels: [{ matched: 3, places: 9 }] } })).toBe(false);
    expect(mirrorWarns({ levels: [{ matched: 5, places: 12 }] })).toBe(false);
  });

  it('says the clues that line up from most places in the engine’s words', () => {
    expect(weakLines({ weak: [{ id: 'c1', share: 0.96, says: 'The road lines up in 96% of the views here: it tells little.' }, { id: 'c2' }] })).toEqual([
      'The road lines up in 96% of the views here: it tells little.',
    ]);
    expect(weakLines({})).toEqual([]);
  });

  it('says the clues whose kind was not loaded in the engine’s words', () => {
    expect(unloadedLines({ unloaded: [{ id: 'c2', says: " Towers weren't loaded for this area: load the map data again. " }, { id: 'c4', says: '' }] })).toEqual([
      "Towers weren't loaded for this area: load the map data again.",
    ]);
    expect(unloadedLines({ weak: [{ id: 'c1', says: 'The road tells little.' }] })).toEqual([]);
  });

  it('says which sure clue ruled ground out', () => {
    expect(ruledOutLines({ ruled_out: [{ id: 'c6', places: 1200 }, { id: 'c1', places: 0 }] }, CLUES)).toEqual([
      'The water, said for sure, rules out 1,200 places.',
    ]);
  });

  it('names the sources it ran without in one sentence', () => {
    expect(missingLine([])).toBe('');
    expect(missingLine(['Overture'])).toBe('Ran without Overture, which could not be read.');
    expect(missingLine(['Overture', 'ESA WorldCover', 'OpenStreetMap'])).toBe('Ran without Overture, ESA WorldCover and OpenStreetMap, which could not be read.');
  });

  it('says how long it took and the credits', () => {
    expect(tookLine(2.14)).toBe('Scored in 2.1 s');
    expect(tookLine(31.6)).toBe('Scored in 32 s');
    expect(tookLine(null)).toBe('');
    expect(creditsLine(['© OpenStreetMap contributors', '', 'Overture Maps Foundation'])).toBe('© OpenStreetMap contributors · Overture Maps Foundation');
  });

  it('says a distance in the analyst’s units, as the engine rounds it in metres', () => {
    expect([8, 640, 1234, 2000, 12_400].map((m) => distanceWords(m))).toEqual(['10 m', '640 m', '1.2 km', '2 km', '12 km']);
    expect([100, 400, 1609, 30_000].map((m) => distanceWords(m, 'imperial'))).toEqual(['330 ft', '1,310 ft', '1.0 mi', '19 mi']);
    expect(distanceWords(Number.NaN)).toBe('');
  });

  it('says the engine’s other distances again in the analyst’s units', () => {
    expect(inUnits('No road on the map that way, 150 m to 4 km', 'imperial')).toBe('No road on the map that way, 490 ft to 2.5 mi');
    expect(inUnits('No road on the map that way, 150 m to 4 km', 'metric')).toBe('No road on the map that way, 150 m to 4 km');
    expect(inUnits('', 'imperial')).toBe('');
  });

  it('reads a cell of the heat and a tile of the coverage', () => {
    expect(cellLine({ matched: 4, heading: 212 }, 5)).toBe('4 of 5 here · facing 212° SW');
    expect(cellLine({ matched: 4, heading: null }, 5)).toBe('4 of 5 here');
    expect(cellLine(null, 5)).toBe('');
    expect(coverageTip({ all: 240, share: 0.15 })).toBe('OpenStreetMap holds 15% of the 240 buildings known here');
    expect(coverageTip({ all: 0, share: null })).toBe('No buildings known here');
  });
});

describe('a result that says what the map holds against each place', () => {
  const RESULT = {
    of: 5,
    levels: [
      { against: 0, matched: 5, places: 14 },
      { against: 0, matched: 4, places: 60 },
      { against: 0, matched: 3, places: 200 },
      { against: 0, matched: 1, places: 10 },
      { against: 0, matched: 0, places: 1200 },
      { against: 1, matched: 5, places: 300 },
      { against: 1, matched: 2, places: 20 },
      { against: 1, matched: 0, places: 40 },
      { against: 2, matched: 3, places: 9000 },
    ],
    spots: [],
  };

  it('is told from a first-kind one by what it carries', () => {
    expect(tiered(RESULT)).toBe(true);
    expect(tiered({ of: 2, levels: [{ matched: 2, places: 3 }], spots: [{ against: 0 }] })).toBe(true);
    expect(tiered({ heat: { against: 'AAA=' } })).toBe(true);
    expect(tiered({ of: 2, levels: [{ matched: 2, places: 3 }], spots: [{ matched: 2 }] })).toBe(false);
    expect(tiered(null)).toBe(false);
    expect(againstOf({ against: 2 })).toBe(2);
    expect(againstOf({ matched: 2 })).toBe(0);
  });

  it('reads its levels in the heat’s tiers, as counts, each with the heat’s look', () => {
    const lines = levelLines(RESULT);
    expect(lines.map((line) => line.text)).toEqual([
      '14 places with nothing against · all 5 found',
      '60 with nothing against · 4 found',
      '210 with nothing against · 1 to 3 found',
      '320 with 1 against',
      '10,240 others, not drawn',
    ]);
    expect(lines.map((line) => line.look)).toEqual([LOOKS[0], LOOKS[1], LOOKS[2], LOOKS[3], null]);
    for (const line of lines) expect(line.text).not.toMatch(/%|probab|likel|chance/i);
  });

  it('says first when no place has nothing against, and the best clear tier is the brightest however few it finds', () => {
    const none = levelLines({ of: 3, levels: [{ against: 1, matched: 3, places: 7 }, { against: 2, matched: 1, places: 90 }] });
    expect(none.map((line) => line.text)).toEqual(['No place with nothing against', '7 places with 1 against', '90 others, not drawn']);
    const few = levelLines({ of: 4, levels: [{ against: 0, matched: 2, places: 1 }, { against: 0, matched: 1, places: 30 }] });
    expect(few.map((line) => [line.text, line.look])).toEqual([
      ['1 place with nothing against · 2 found', LOOKS[0]],
      ['30 with nothing against · 1 found', LOOKS[1]],
    ]);
    const silent = levelLines({ of: 2, levels: [{ against: 0, matched: 0, places: 400 }] });
    expect(silent.map((line) => line.text)).toEqual(['No place with nothing against', '400 places with more against, or nothing found']);
  });

  it('keeps a first-kind result’s levels, each with its look', () => {
    const lines = levelLines({ of: 5, levels: [{ matched: 5, places: 12 }, { matched: 4, places: 340 }, { matched: 2, places: 9000 }] });
    expect(lines.map((line) => [line.text, line.look])).toEqual([
      ['12 places match all 5', LOOKS[0]],
      ['340 match 4', LOOKS[1]],
      ['9,000 match 2', null],
    ]);
  });

  const spot = {
    lat: 45,
    lon: 6,
    heading: 212,
    matched: 3,
    against: 1,
    of: 5,
    clues: [
      { id: 'c1', state: 'found', ok: true, at: [45.001, 6.002], why: 'A road along the drawn line, 60 m away at 205°', origin: 'OpenStreetMap' },
      { id: 'c2', state: 'against', ok: false, why: 'A nearer tower stands in front of it on the map' },
      { id: 'c3', state: 'unknown', ok: false, why: 'No place of worship on the map that way: the map may lack it' },
      { id: 'c4', state: 'checked', ok: true, why: '' },
      { id: 'c5', state: 'found', ok: true },
    ],
  };

  it('heads a spot with what it finds, and names what is against it', () => {
    expect(spotTitle(spot)).toBe('Facing 212° SW · 3 of 5 found');
    expect(againstLine(spot, CLUES)).toBe('Against: the first tower');
    expect(againstLine({ ...spot, against: 0 }, CLUES)).toBe('Nothing against');
    const two = { against: 2, clues: [{ id: 'c1', state: 'against' }, { id: 'c3', state: 'against' }] };
    expect(againstLine(two, CLUES)).toBe('Against: the road and the place of worship');
    // the engine counts more than it names: a count
    expect(againstLine({ against: 4, clues: [] }, CLUES)).toBe('4 against');
    expect(againstLine({ matched: 2, of: 3 }, CLUES)).toBe('');
  });

  it('says each clue’s state there, a clue said nothing of being one the map cannot tell', () => {
    const lines = clueLines(spot, CLUES);
    expect(lines.map((line) => [line.id, line.state, line.ok])).toEqual([
      ['c1', 'found', true],
      ['c2', 'against', false],
      ['c3', 'unknown', false],
      ['c4', 'checked', true],
      ['c5', 'found', true],
      ['c6', 'unknown', false],
    ]);
    expect(lines[1].why).toBe('A nearer tower stands in front of it on the map');
    expect(lines[3].why).toBe('Checked on the imagery');
    expect(clueLines({ clues: [{ id: 'c2', state: 'against' }] }, CLUES)[1].why).toBe('The map holds none there');
    expect(stateOf({ ok: true })).toBe('found');
    expect(stateOf({ ok: false })).toBe('unknown');
    expect(stateOf({ state: 'odd', ok: true })).toBe('found');
    expect(stateOf(undefined)).toBe('unknown');
  });

  it('says when the top tier holds too many places to narrow it yet', () => {
    const tiers = (top, rest) => ({ of: 3, levels: [{ against: 0, matched: 3, places: top }, { against: 1, matched: 2, places: rest }] });
    expect(wideTop(tiers(5150, 21_480))).toBe(true);
    expect(wideTop(tiers(14, 9000))).toBe(false);
    // a fifth of the places, even under a thousand
    expect(wideTop(tiers(300, 600))).toBe(true);
    expect(wideTop({ of: 3, levels: [] })).toBe(false);
  });

  it('groups the places one clue short by the clue and what the map says of it, nothing against first', () => {
    const result = {
      all_but_one: [
        { lat: 1, lon: 1, heading: 0, missing: 'c2', state: 'against' },
        { lat: 2, lon: 2, heading: 0, missing: 'c3', state: 'unknown' },
        { lat: 3, lon: 3, heading: 0, missing: 'c2', state: 'against' },
        { lat: 4, lon: 4, heading: 0, missing: 'c2', state: 'unknown' },
      ],
    };
    const groups = allButOneGroups(result, CLUES);
    expect(groups.map((group) => [group.text, group.places.map((one) => one.index)])).toEqual([
      ['All but the place of worship, not on the map here: check it on the imagery', [1]],
      ['All but the first tower, not on the map here: check it on the imagery', [3]],
      ['Only the first tower against: check it on the imagery', [0, 2]],
    ]);
    expect(new Set(groups.map((group) => group.key)).size).toBe(3);
    expect(nearTip(result.all_but_one[0], CLUES)).toBe('Only the first tower against');
    expect(nearTip(result.all_but_one[1], CLUES)).toBe('All but the place of worship, not on the map here');
    expect(nearTip({ missing: 'c1' }, CLUES)).toBe('Matches all but the road');
    expect(nearState(result.all_but_one[0])).toBe('against');
    expect(nearState({ missing: 'c1' })).toBe('unknown');
  });

  it('draws a place one short in its tier', () => {
    expect(nearLook({ missing: 'c1', state: 'against' }, { of: 5, clearBest: 5, tiers: true })).toBe(LOOKS[3]);
    expect(nearLook({ missing: 'c1', state: 'unknown' }, { of: 5, clearBest: 5, tiers: true })).toBe(LOOKS[1]);
    // the most any clear place finds is four: these are among the best
    expect(nearLook({ missing: 'c1', state: 'unknown' }, { of: 5, clearBest: 4, tiers: true })).toBe(LOOKS[0]);
    expect(nearLook({ missing: 'c1' }, { of: 5 })).toBe(LOOKS[1]);
  });

  it('reads a cell under the pointer with what is against it', () => {
    expect(cellLine({ matched: 4, heading: 212, against: 0 }, 5)).toBe('Nothing against · 4 of 5 found here · facing 212° SW');
    expect(cellLine({ matched: 2, heading: null, against: 1 }, 5)).toBe('1 against · 2 of 5 found here');
    expect(cellLine({ matched: 4, heading: null, against: null }, 5)).toBe('4 of 5 here');
  });

  it('says the analyst’s checks it counted', () => {
    expect(checksLine(0)).toBe('');
    expect(checksLine(undefined)).toBe('');
    expect(checksLine(1)).toBe('Your check on the imagery is counted.');
    expect(checksLine(3)).toBe('Your 3 checks on the imagery are counted.');
  });

  it('counts the places read only roughly in each line, so a rough count can be marked', () => {
    const lines = levelLines({
      of: 3,
      levels: [
        { against: 0, matched: 3, places: 40, unread: 12 },
        { against: 0, matched: 2, places: 60 },
        { against: 1, matched: 3, places: 9, unread: 2 },
      ],
    });
    expect(lines.map((line) => [line.key, line.unread])).toEqual([
      ['a0-best', 12],
      ['a0-next', 0],
      ['a1', 2],
    ]);
    expect(levelLines({ of: 2, levels: [{ matched: 2, places: 5, unread: 3 }] })[0].unread).toBe(3);
  });
});
