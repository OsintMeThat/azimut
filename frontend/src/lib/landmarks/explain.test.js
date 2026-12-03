import { describe, expect, it } from 'vitest';
import {
  allButOneGroups,
  capital,
  cellLine,
  clueLines,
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
  });

  it('lists every clue in the search’s order, each found or not with why', () => {
    const lines = clueLines(spot, CLUES);
    expect(lines.map((line) => line.id)).toEqual(['c1', 'c2', 'c3', 'c4', 'c5', 'c6']);
    expect(lines[0]).toEqual({
      id: 'c1',
      name: 'The road',
      ok: true,
      why: 'A road 640 m away at 205°',
      origin: 'OpenStreetMap',
      at: { lat: 45.001, lon: 6.002 },
    });
    expect(lines[2]).toMatchObject({ ok: false, why: 'Not on the map that way', origin: '', at: null });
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
    expect(mirrorLine({ of: 5, levels, mirror: { levels: [{ matched: 5, places: 2 }] } })).toBe('Mirrored, 2 places match all 5, against 12 as clicked.');
    expect(mirrorLine({ of: 5, levels, mirror: { levels: [{ matched: 3, places: 9 }] } })).toBe(
      'Mirrored, no place matches all 5: these landmarks tell places apart.'
    );
    expect(mirrorLine({ of: 5, levels: [{ matched: 4, places: 7 }], mirror: { levels: [{ matched: 4, places: 1 }] } })).toBe(
      'Mirrored, 1 place matches 4 of 5, against 7 as clicked.'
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
