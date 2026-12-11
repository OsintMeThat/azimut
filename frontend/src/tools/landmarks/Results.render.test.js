// @vitest-environment happy-dom
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { flushSync, mount, unmount } from 'svelte';

/** Landmarks' results, and a spot's card: what each says, and what each press sends out. */

const geolocating = { caseId: null, scene: null };
const dropLead = vi.fn(async () => ({ id: 'l1', n: 2 }));
vi.mock('../../lib/geolocating.svelte.js', () => ({ geolocating, dropLead: (...args) => dropLead(...args) }));
const openMapAt = vi.fn();
vi.mock('../../lib/navigate.js', () => ({ openMapAt: (...args) => openMapAt(...args) }));

const { caseState, prefs } = await import('../../lib/state.svelte.js');
const { default: Results } = await import('./Results.svelte');

const CLUES = [
  { id: 'c1', kind: 'road', bearing: -20, band: 'near' },
  { id: 'c2', kind: 'tower', bearing: 5, band: 'mid' },
  { id: 'c3', kind: 'worship', bearing: 12, band: 'mid' },
  { id: 'c4', kind: 'trees', bearing: -30, band: 'near' },
  { id: 'c5', kind: 'water', side: 'right', band: 'near', seen: false, sure: true },
];
const RESULT = {
  of: 5,
  levels: [
    { matched: 5, places: 12 },
    { matched: 4, places: 340 },
    { matched: 3, places: 2100 },
    { matched: 2, places: 9000 },
  ],
  spots: [
    {
      lat: 45.1234,
      lon: 6.5678,
      heading: 212,
      matched: 5,
      of: 5,
      clues: [
        { id: 'c1', ok: true, at: [45.124, 6.567], distance_m: 64, azimuth: 205, origin: 'OpenStreetMap', why: 'A road 60 m away at 205°' },
        { id: 'c2', ok: true, at: [45.13, 6.57], distance_m: 903, azimuth: 217, origin: 'Overture', why: 'A tower 900 m away at 217°' },
        { id: 'c3', ok: true, why: 'A mosque 1.2 km away at 224°' },
        { id: 'c4', ok: true, why: 'Trees 120 m away at 182°' },
        { id: 'c5', ok: true, why: 'No water on the right within 300 m' },
      ],
      holds: [{ id: 'c2', rank_without: 40 }, { id: 'c1', rank_without: 3 }],
    },
    { lat: 45.2, lon: 6.6, heading: 90, matched: 4, of: 5, clues: [{ id: 'c1', ok: true, why: 'A road' }], holds: [] },
  ],
  all_but_one: [
    { lat: 45.3, lon: 6.7, heading: 30, missing: 'c3' },
    { lat: 45.31, lon: 6.71, heading: 40, missing: 'c3' },
    { lat: 45.32, lon: 6.72, heading: 50, missing: 'c2' },
  ],
  mirror: { levels: [{ matched: 5, places: 9 }], says: "Mirrored, 9 places match all 5: these landmarks don't tell places apart." },
  thin: ['OpenStreetMap has 15% of the buildings Overture holds here.'],
  ruled_out: [{ id: 'c5', places: 1200 }],
  credits: ['© OpenStreetMap contributors', 'Overture Maps Foundation', 'ESA WorldCover 2021'],
  missing: ['Overture'],
  took_s: 2.1,
};

let live = null;
const onselect = vi.fn();
const onlay = vi.fn();

function show(props = {}) {
  const target = document.createElement('div');
  document.body.append(target);
  live = mount(Results, { target, props: { result: RESULT, clues: CLUES, onselect, onlay, ...props } });
  flushSync();
}

const text = () => document.body.textContent.replace(/\s+/g, ' ');
const buttons = (label) => [...document.querySelectorAll('button')].filter((one) => one.textContent.replace(/\s+/g, ' ').trim() === label);

beforeEach(() => {
  vi.clearAllMocks();
  geolocating.caseId = null;
  geolocating.scene = null;
  caseState.current = { id: 'case-1' };
  prefs.units = 'metric';
});

afterEach(() => {
  if (live) unmount(live);
  live = null;
  document.body.innerHTML = '';
});

describe('the levels', () => {
  it('says how many places match each number of clues, never a probability', () => {
    show();
    const lines = [...document.querySelectorAll('.lr-levels li')].map((li) => li.textContent.trim());
    expect(lines).toEqual(['12 places match all 5', '340 match 4', '2,100 match 3', '9,000 match 2']);
    expect(text()).toContain('A count of clues matched, not a probability.');
    // the levels and the spots are counts: the only share said is the map's own (its thin lines)
    expect(document.querySelector('.lr-levels').textContent).not.toContain('%');
    expect(document.querySelector('.lr-spots').textContent).not.toContain('%');
  });

  it('swatches each level in the heat’s colour, hollow for one the map does not draw', () => {
    show();
    const swatches = [...document.querySelectorAll('.lr-swatch')];
    expect(swatches[0].classList.contains('hollow')).toBe(false);
    expect(swatches[0].style.getPropertyValue('--swatch')).toBe('#fde725');
    // half the clues and up is drawn: 2 of 5 is not
    expect(swatches[3].classList.contains('hollow')).toBe(true);
  });

  it('shows nothing before a result', () => {
    show({ result: null });
    expect(document.querySelector('.lr').textContent.trim()).toBe('');
  });
});

describe('the spots', () => {
  it('lists each with where it faces and how many clues it matches', () => {
    show();
    const heads = [...document.querySelectorAll('.sc-head strong')].map((one) => one.textContent);
    expect(heads).toEqual(['Facing 212° SW · 5 of 5', 'Facing 90° E · 4 of 5']);
    // folded until picked
    expect(document.querySelector('.sc-body')).toBeNull();
  });

  it('picks one on a press, and lets it go on a second', () => {
    show();
    document.querySelectorAll('.sc-head')[1].click();
    expect(onselect).toHaveBeenLastCalledWith('s:1');
    unmount(live);
    document.body.innerHTML = '';
    show({ selected: 's:1' });
    document.querySelectorAll('.sc-head')[1].click();
    expect(onselect).toHaveBeenLastCalledWith(null);
  });

  it('opens the spot picked: each clue found or not, with why, and what holds it', () => {
    show({ selected: 's:0' });
    const body = document.querySelector('.sc-body');
    const rows = [...body.querySelectorAll('.sc-clues li')];
    expect(rows.map((row) => row.querySelector('.sc-name').textContent)).toEqual([
      'The road',
      'The tower',
      'The place of worship',
      'The trees',
      'The water',
    ]);
    expect(rows.every((row) => row.classList.contains('found'))).toBe(true);
    expect(rows[1].textContent).toContain('A tower 900 m away at 217°');
    // where the map has each from, quietly after why
    expect(rows[0].querySelector('.sc-origin').textContent).toBe(' · OpenStreetMap');
    expect(rows[1].querySelector('small').textContent).toBe('A tower 900 m away at 217° · Overture');
    expect(rows[2].querySelector('.sc-origin')).toBeNull();
    expect([...body.querySelectorAll('.sc-holds li')].map((li) => li.textContent)).toEqual(['Without the tower, it falls to 40th.']);
  });

  it('says the distances in the analyst’s units', () => {
    prefs.units = 'imperial';
    show({ selected: 's:0' });
    const rows = [...document.querySelectorAll('.sc-body .sc-clues li')];
    expect(rows[0].querySelector('small').textContent).toBe('A road 210 ft away at 205° · OpenStreetMap');
    expect(rows[1].querySelector('small').textContent).toBe('A tower 0.6 mi away at 217° · Overture');
  });

  it('marks a clue not found as one the map cannot tell, and says why', () => {
    show({ selected: 's:1' });
    const rows = [...document.querySelectorAll('.sc-body .sc-clues li')];
    expect(rows[0].classList.contains('found')).toBe(true);
    expect(rows[2].classList.contains('unknown')).toBe(true);
    expect(rows[2].querySelector('.sc-mark').textContent.trim()).toBe('?');
    expect(rows[2].querySelector('.sc-mark').getAttribute('aria-label')).toBe('Not on the map here');
    expect(rows[2].textContent).toContain('Not on the map that way');
  });

  it('takes a bare index as a spot', () => {
    show({ selected: 0 });
    expect(document.querySelectorAll('.sc-body')).toHaveLength(1);
  });

  it('lays the plan at the spot, facing its way', () => {
    show({ selected: 's:0' });
    buttons('Lay the plan here')[0].click();
    expect(onlay).toHaveBeenCalledWith({ lat: 45.1234, lon: 6.5678, heading: 212 });
  });

  it('opens the spot in Satellite while no scene is being geolocated', () => {
    show({ selected: 's:0' });
    expect(buttons('Add as lead')).toHaveLength(0);
    buttons('Open in Satellite')[0].click();
    expect(openMapAt).toHaveBeenCalledWith('satellite', { lat: 45.1234, lon: 6.5678, zoom: 17 });
  });

  it('adds the spot as a lead while the case geolocates a scene', async () => {
    geolocating.caseId = 'case-1';
    geolocating.scene = { id: 'd1' };
    show({ selected: 's:0' });
    buttons('Add as lead')[0].click();
    await Promise.resolve();
    expect(dropLead).toHaveBeenCalledWith('case-1', { lat: 45.1234, lon: 6.5678 });
    expect(openMapAt).not.toHaveBeenCalled();
  });

  it('hands the lead press to the tool when it takes it', () => {
    const onlead = vi.fn();
    show({ selected: 's:0', onlead });
    buttons('Open in Satellite')[0].click();
    expect(onlead).toHaveBeenCalledWith(RESULT.spots[0]);
    expect(openMapAt).not.toHaveBeenCalled();
  });

  it('says so when no place stands out', () => {
    show({ result: { ...RESULT, spots: [] } });
    expect(text()).toContain('No place stands out: loosen a clue, tick May be missing from the map on one, or widen the area.');
    unmount(live);
    document.body.innerHTML = '';
    // a pattern's says its things, and the radius it can widen
    show({ result: { ...RESULT, radius_m: 500, spots: [] } });
    expect(text()).toContain('No place stands out: tick May be missing from the map on a thing, widen the radius or the area.');
  });
});

describe('the places one clue short', () => {
  it('groups them by the clue they miss, naming it', () => {
    show();
    const groups = [...document.querySelectorAll('.lr-group')];
    expect(groups.map((group) => group.querySelector('.lr-say').textContent)).toEqual([
      'Matches all but the place of worship: check that one',
      'Matches all but the tower: check that one',
    ]);
    expect(groups[0].querySelectorAll('.lr-near-row')).toHaveLength(2);
    expect(groups[0].querySelector('.lr-near-row').textContent).toContain('Facing 30° NE');
  });

  it('picks one on a press, and offers the same acts once picked', () => {
    show();
    document.querySelectorAll('.lr-near-row')[2].click();
    expect(onselect).toHaveBeenLastCalledWith('n:2');
    unmount(live);
    document.body.innerHTML = '';
    show({ selected: 'n:2' });
    buttons('Lay the plan here')[0].click();
    expect(onlay).toHaveBeenCalledWith({ lat: 45.32, lon: 6.72, heading: 50 });
  });
});

describe('what to keep in mind', () => {
  it('says the clues that tell little here, quietly under the levels', () => {
    show({ result: { ...RESULT, weak: [{ id: 'c1', share: 0.96, says: 'The road lines up in 96% of the views here: it tells little.' }] } });
    const weak = [...document.querySelectorAll('.lr-levels .lr-weak')];
    expect(weak.map((one) => one.textContent)).toEqual(['The road lines up in 96% of the views here: it tells little.']);
    expect(weak[0].classList.contains('quiet')).toBe(true);
  });

  it('says a clue whose kind was not loaded, plainly, above the quiet lines', () => {
    const says = "Towers weren't loaded for this area: load the map data again.";
    show({ result: { ...RESULT, unloaded: [{ id: 'c2', says }], weak: [{ id: 'c1', share: 0.96, says: 'The road tells little.' }] } });
    const lines = [...document.querySelectorAll('.lr-levels .lr-say')].map((one) => one.textContent);
    expect(lines.indexOf(says)).toBeGreaterThan(-1);
    expect(lines.indexOf(says)).toBeLessThan(lines.indexOf('The road tells little.'));
    expect(document.querySelector('.lr-unloaded').classList.contains('quiet')).toBe(false);
  });

  it('says nothing of the mirror, and warns of nothing, when no place matched', () => {
    show({ result: { ...RESULT, levels: [], spots: [], all_but_one: [], thin: [], ruled_out: [], missing: [], mirror: { levels: [], says: '' } } });
    expect(document.querySelector('.lr-notes')).toBeNull();
    expect(text()).not.toContain('Mirrored');
  });

  it('says the mirrored run, warning when it did as well, the thin map, what was ruled out and what is missing', () => {
    show();
    const notes = [...document.querySelectorAll('.lr-note')];
    expect(notes.map((note) => note.textContent)).toEqual([
      "Mirrored, 9 places match all 5: these landmarks don't tell places apart.",
      'OpenStreetMap has 15% of the buildings Overture holds here.',
      'The water, said for sure, rules out 1,200 places.',
      'Ran without Overture, which could not be read.',
    ]);
    expect(notes[0].classList.contains('warn')).toBe(true);
    expect(notes[3].classList.contains('warn')).toBe(true);
  });

  it('ends on the time it took and the credits', () => {
    show();
    const foot = document.querySelector('.lr-foot').textContent.replace(/\s+/g, ' ');
    expect(foot).toContain('Scored in 2.1 s');
    expect(foot).toContain('© OpenStreetMap contributors · Overture Maps Foundation · ESA WorldCover 2021');
  });
});

describe('a result that says what the map holds against each place', () => {
  const V2 = {
    of: 5,
    levels: [
      { against: 0, matched: 5, places: 14 },
      { against: 0, matched: 4, places: 60 },
      { against: 1, matched: 4, places: 320 },
      { against: 2, matched: 3, places: 9000 },
    ],
    heat: null,
    spots: [
      {
        lat: 45.1234,
        lon: 6.5678,
        heading: 212,
        matched: 4,
        against: 0,
        of: 5,
        clues: [
          { id: 'c1', state: 'found', ok: true, why: 'A road along the drawn line, 60 m away at 205°', origin: 'OpenStreetMap' },
          { id: 'c2', state: 'checked', ok: true, why: 'A tower on the imagery, as checked', origin: 'Imagery, checked' },
          { id: 'c3', state: 'unknown', ok: false, why: 'No place of worship on the map that way: the map may lack it' },
          { id: 'c4', state: 'found', ok: true, why: 'Trees 120 m away at 182°' },
          { id: 'c5', state: 'found', ok: true, why: 'No water on the right within 300 m' },
        ],
        holds: [],
      },
      {
        lat: 45.2,
        lon: 6.6,
        heading: 90,
        matched: 4,
        against: 1,
        of: 5,
        clues: [
          { id: 'c1', state: 'found', ok: true },
          { id: 'c2', state: 'against', ok: false, why: 'A nearer tower stands in front of it on the map' },
          { id: 'c3', state: 'found', ok: true },
          { id: 'c4', state: 'found', ok: true },
          { id: 'c5', state: 'found', ok: true },
        ],
        holds: [],
      },
    ],
    all_but_one: [
      { lat: 45.3, lon: 6.7, heading: 30, missing: 'c3', state: 'against' },
      { lat: 45.31, lon: 6.71, heading: 40, missing: 'c3', state: 'against' },
      { lat: 45.32, lon: 6.72, heading: 50, missing: 'c2', state: 'unknown' },
    ],
    worth: [{ id: 'c1', share: 0.96, says: 'The road is found in 96% of the views.' }],
    weak: [{ id: 'c1', share: 0.96, says: 'The road lines up in 96% of the views here: it tells little.' }],
    checks_used: 2,
    credits: [],
    missing: [],
  };
  const onlookcloser = vi.fn();

  it('lists the levels in the heat’s tiers, swatched as the heat draws them: the top tier alone until asked', () => {
    const onweaker = vi.fn();
    show({ result: V2, onweaker });
    const lines = [...document.querySelectorAll('.lr-levels li')].map((li) => li.textContent.trim());
    expect(lines).toEqual(['14 places with nothing against · all 5 found', '60 with nothing against · 4 found', '320 with 1 against', '9,000 others, not drawn']);
    const hollow = () => [...document.querySelectorAll('.lr-swatch')].map((one) => one.classList.contains('hollow'));
    expect(hollow()).toEqual([false, true, true, true]);
    expect([...document.querySelectorAll('.lr-levels li.faint')]).toHaveLength(2);
    expect(text()).toContain('Counts of places, not a probability.');
    expect(document.querySelector('.lr-levels').textContent).not.toContain('%');
    const weaker = document.querySelector('.lr-weaker');
    expect(weaker.textContent.trim()).toBe('Show weaker');
    expect(weaker.getAttribute('aria-pressed')).toBe('false');
    weaker.click();
    expect(onweaker).toHaveBeenCalledWith(true);
    unmount(live);
    document.body.innerHTML = '';
    show({ result: V2, onweaker, weaker: true });
    expect(hollow()).toEqual([false, false, false, true]);
    expect(document.querySelector('.lr-weaker').textContent.trim()).toBe('Top tier only');
  });

  it('says beside a wide top tier that these clues don’t narrow it yet, with the coach’s one hint', () => {
    const wide = { ...V2, levels: [{ against: 0, matched: 5, places: 5150 }, { against: 2, matched: 3, places: 16330 }] };
    show({ result: wide });
    const note = document.querySelector('.lr-wide');
    expect(note.textContent).toContain('These clues don’t narrow it yet:');
    expect(note.textContent.replace('These clues don’t narrow it yet:', '').trim().length).toBeGreaterThan(10);
    unmount(live);
    document.body.innerHTML = '';
    // 14 places of 9,394: narrow enough, nothing said
    show({ result: V2 });
    expect(document.querySelector('.lr-wide')).toBeNull();
  });

  it('says what is against a spot and where it is as two parts, its coordinates a press from the clipboard', async () => {
    const writeText = vi.fn(async () => {});
    Object.defineProperty(navigator, 'clipboard', { value: { writeText }, configurable: true });
    show({ result: V2, selected: 's:0' });
    const sub = document.querySelector('.sc-sub');
    // two parts, the dot between them drawn by the card, so the text never runs "Nothing against45.12…"
    expect([...sub.children].map((one) => one.className.split(' ')[0])).toEqual(['sc-against', 'mono']);
    const copy = document.querySelector('.sc-copy');
    expect(copy.getAttribute('aria-label')).toBe('Copy its coordinates');
    copy.click();
    await Promise.resolve();
    expect(writeText).toHaveBeenCalledWith(sub.querySelector('.sc-where').textContent);
  });

  it('says the places tied at the best level, and what the search read of the camera with its own sentence', () => {
    const onusefitted = vi.fn();
    const tied = { against: 0, matched: 5, places: 14, shown: 2, says: '14 places match all 5 with nothing against: the 2 the drawing fits best are shown.' };
    const says = 'Read through a lens about 75° wide, the eye about 2.4 m up: others fit about as well here, this one a little better.';
    const read = { ...V2, tied, dropped: ['worship', 'buildings'], spots: [{ ...V2.spots[0], fitted: { fov_deg: 74.6, eye_height_m: 2.4, says } }, V2.spots[1]] };
    show({ result: read, selected: 's:0', onusefitted });
    expect(document.querySelector('.lr-tied').textContent).toBe(tied.says);
    // a big area's coarser read is said once, in Map data, not here
    expect(document.querySelector('.lr-dropped')).toBeNull();
    const line = document.querySelector('.sc-fitted');
    expect(line.textContent).toContain("Lens: about 75°, a phone's ×1 · Height: about 2.4 m");
    expect(line.querySelector('.sc-fitted-says').textContent).toBe(says);
    [...line.querySelectorAll('button')].find((one) => one.textContent.trim() === 'Use it').click();
    expect(onusefitted).toHaveBeenCalledWith({ fov_deg: 75, eye_height_m: 2.4, says });
  });

  it('says a query cut at its limit beside the thin map, never leaving it unsaid', () => {
    const cut = 'The script of the tower was cut at 5,000 elements: places past them were not searched.';
    show({ result: { ...V2, said: [cut], thin: ['OpenStreetMap is thin here.'] } });
    const notes = [...document.querySelectorAll('.lr-notes .lr-note')].map((one) => one.textContent);
    expect(notes).toContain(cut);
    expect(document.querySelector('.lr-said').textContent).toBe(cut);
    unmount(live);
    document.body.innerHTML = '';
    show({ result: V2 });
    expect(document.querySelector('.lr-said')).toBeNull();
  });

  it('marks a level whose count is rough, and says the places read only roughly with the other notes', () => {
    const unread = { places: 12, says: '12 places could rank as high as the best but were read only roughly: the search ran out of time.' };
    const levels = [{ ...V2.levels[0], unread: 12 }, ...V2.levels.slice(1)];
    show({ result: { ...V2, levels, unread } });
    const rough = [...document.querySelectorAll('.lr-levels li')].map((li) => Boolean(li.querySelector('.lr-rough')));
    expect(rough).toEqual([true, false, false, false]);
    expect(document.querySelector('.lr-rough').getAttribute('aria-label')).toBe('12 of them read only roughly');
    expect(document.querySelector('.lr-said').textContent).toBe(unread.says);
    unmount(live);
    document.body.innerHTML = '';
    // the tied line says them already: no second note
    const tied = { against: 0, matched: 5, places: 14, shown: 2, unread: 12, says: '14 places match all 5 with nothing against: the 2 the drawing fits best are shown; 12 of them read only roughly.' };
    show({ result: { ...V2, levels, unread, tied } });
    expect(document.querySelector('.lr-said')).toBeNull();
    expect(text().match(/read only roughly/g)).toHaveLength(1);
    unmount(live);
    document.body.innerHTML = '';
    show({ result: { ...V2, unread: null } });
    expect(document.querySelector('.lr-rough')).toBeNull();
    expect(document.querySelector('.lr-said')).toBeNull();
  });

  it('says how equal places are ordered, under the spots, only when places are tied', () => {
    show({ result: V2 });
    expect(text()).not.toContain('Equal places');
    unmount(live);
    document.body.innerHTML = '';
    show({ result: { ...V2, tied: { against: 0, matched: 5, places: 14, shown: 2, says: '14 places match all 5.' } } });
    expect(text()).toContain('Equal places: the one holding its clues closest comes first.');
  });

  it('leaves what each clue tells to the coach', () => {
    show({ result: V2 });
    expect(document.querySelector('.lr-weak')).toBeNull();
  });

  it('heads each spot with what it finds and names what is against it', () => {
    show({ result: V2 });
    const heads = [...document.querySelectorAll('.sc-head strong')].map((one) => one.textContent);
    expect(heads).toEqual(['Facing 212° SW · 4 of 5 found', 'Facing 90° E · 4 of 5 found']);
    const against = [...document.querySelectorAll('.sc-against')].map((one) => one.textContent);
    expect(against).toEqual(['Nothing against', 'Against: the tower']);
    expect(document.querySelectorAll('.sc-against.clear')).toHaveLength(1);
  });

  it('opens a spot on each clue’s state: found, checked, against with why, not on the map here', () => {
    show({ result: V2, selected: 's:1' });
    const rows = [...document.querySelectorAll('.sc-body .sc-clues li')];
    expect(rows.map((row) => row.className.split(' ').find((name) => ['found', 'against', 'unknown', 'checked'].includes(name)))).toEqual([
      'found',
      'against',
      'found',
      'found',
      'found',
    ]);
    expect(rows[1].querySelector('.sc-mark').getAttribute('aria-label')).toBe('Against');
    expect(rows[1].textContent).toContain('A nearer tower stands in front of it on the map');
    unmount(live);
    document.body.innerHTML = '';
    show({ result: V2, selected: 's:0' });
    const first = [...document.querySelectorAll('.sc-body .sc-clues li')];
    expect(first[1].classList.contains('checked')).toBe(true);
    expect(first[1].querySelector('.sc-mark').getAttribute('aria-label')).toBe('Checked on the imagery');
    expect(first[1].textContent).toContain('Imagery, checked');
    expect(first[2].querySelector('.sc-mark').textContent.trim()).toBe('?');
  });

  it('looks closer at the best spots, every clue there, or at one, found clues included', () => {
    show({ result: V2, onlookcloser });
    const head = document.querySelector('.lr-closer');
    expect(head.textContent.trim()).toBe('Look closer');
    head.click();
    // the map can be wrong either way: the best places are all offered, not only those it was unsure of
    expect(onlookcloser).toHaveBeenLastCalledWith(V2.spots.slice(0, 5));
    unmount(live);
    document.body.innerHTML = '';
    show({ result: V2, onlookcloser, selected: 's:1' });
    document.querySelector('.sc-body .btn:nth-child(2)').click();
    expect(onlookcloser).toHaveBeenLastCalledWith([V2.spots[1]]);
    unmount(live);
    document.body.innerHTML = '';
    // every clue found: confirmed on the imagery all the same, not just trusted
    const all = { ...V2, spots: [{ ...V2.spots[1], against: 0, clues: V2.spots[1].clues.map((one) => ({ ...one, state: 'found', ok: true })) }] };
    show({ result: all, onlookcloser, selected: 's:0' });
    expect([...document.querySelectorAll('.sc-acts .btn')].map((one) => one.textContent.trim())).toContain('Look closer');
  });

  it('offers no plan to lay at a pattern’s place one short, only a look at the thing it lacks', () => {
    const pattern = {
      of: 2,
      radius_m: 500,
      levels: [{ against: 0, matched: 2, places: 1 }],
      spots: [],
      all_but_one: [{ lat: 16.18, lon: 44.78, missing: 'p2', against: 0, state: 'unknown', within_m: 500 }],
    };
    show({ result: pattern, clues: [{ id: 'p1', kind: 'worship' }, { id: 'p2', kind: 'tower' }], onlookcloser, selected: 'n:0' });
    const acts = [...document.querySelectorAll('.lr-acts .btn')].map((one) => one.textContent.trim());
    expect(acts).not.toContain('Lay the plan here');
    expect(acts).toContain('Look closer');
  });

  it('lists a pattern place’s pairs after its things, offers no plan to lay, and looks closer at every thing', () => {
    const pattern = {
      of: 3,
      radius_m: 500,
      levels: [{ against: 0, matched: 3, places: 1 }],
      spots: [
        {
          lat: 16.18,
          lon: 44.78,
          matched: 3,
          against: 0,
          of: 3,
          within_m: 500,
          clues: [
            { id: 'p1', state: 'found', at: [16.181, 44.781], why: 'A mosque 120 m away' },
            { id: 'p2', state: 'found', at: [16.179, 44.779] },
          ],
          pairs: [{ a: 'p1', b: 'p2', state: 'found', distance_m: 140 }],
        },
      ],
    };
    const items = [
      { id: 'p1', kind: 'worship' },
      { id: 'p2', kind: 'tower' },
    ];
    show({ result: pattern, clues: items, onlookcloser, selected: 's:0' });
    expect(document.querySelector('.sc-head strong').textContent).toBe('Within 500 m · 3 of 3 found');
    const lines = [...document.querySelectorAll('.sc-clues li')];
    expect(lines.at(-1).classList.contains('pair')).toBe(true);
    expect(lines.at(-1).textContent).toContain('The place of worship and the tower');
    expect(lines.at(-1).textContent).toContain('140 m apart');
    const acts = [...document.querySelectorAll('.sc-acts .btn')].map((one) => one.textContent.trim());
    expect(acts).not.toContain('Lay the plan here');
    expect(acts).toContain('Look closer');
  });

  it('offers no Look closer when nothing opens it', () => {
    show({ result: V2, selected: 's:0' });
    expect(document.querySelector('.lr-closer')).toBeNull();
    expect(buttons('Look closer')).toHaveLength(0);
  });

  it('groups the places one clue short by what the map says of that clue, and looks closer at it there', () => {
    show({ result: V2, onlookcloser });
    expect([...document.querySelectorAll('.lr-group .lr-say')].map((one) => one.textContent)).toEqual([
      'All but the tower, not on the map here: check it on the imagery',
      'Only the place of worship against: check it on the imagery',
    ]);
    // one against is drawn in the heat's faint tier
    const dots = [...document.querySelectorAll('.lr-near-dot')].map((dot) => dot.style.getPropertyValue('--swatch'));
    expect(dots.at(-1)).toBe('#21918c');
    document.querySelectorAll('.lr-near-row')[2].click();
    expect(onselect).toHaveBeenLastCalledWith('n:1');
    unmount(live);
    document.body.innerHTML = '';
    show({ result: V2, onlookcloser, selected: 'n:1' });
    buttons('Look closer').at(-1).click();
    expect(onlookcloser).toHaveBeenLastCalledWith([V2.all_but_one[1]], ['c3']);
  });

  it('says the analyst’s checks it counted', () => {
    show({ result: V2 });
    expect([...document.querySelectorAll('.lr-note')].map((note) => note.textContent)).toContain('Your 2 checks on the imagery are counted.');
  });
});

describe('a search from above', () => {
  const b64 = (bytes) => btoa(String.fromCharCode(...bytes));
  const ELEMENTS = [
    { id: 'e1', kind: 'road', shape: { kind: 'line', points: [[0.1, 0.5], [0.9, 0.5]] } },
    { id: 'e2', kind: 'buildings', shape: { kind: 'polygon', points: [[0.6, 0.2], [0.7, 0.2], [0.7, 0.3]] } },
    { id: 'e3', kind: 'field', shape: { kind: 'polygon', points: [[0.1, 0.8], [0.4, 0.8], [0.4, 0.95]] } },
  ];
  const spot = (extra) => ({
    lat: 45.1234,
    lon: 6.5678,
    turn: 212,
    metres_per_px: 1.4,
    height_m: 183,
    score: 0.9,
    odds: 12.1,
    found: 2,
    against: 0,
    unknown: 0,
    of: 2,
    elements: [
      { id: 'e1', kind: 'road', state: 'found', off_m: 2.6, fit: 0.9, origin: 'OpenStreetMap' },
      { id: 'e2', kind: 'buildings', state: 'found', covered: 0.86, fit: 0.86, origin: 'Overture' },
    ],
    frame: [],
    ground: [[1000, 0, -500], [0, -750, 375], [0, 0, 1]],
    ...extra,
  });
  const ABOVE = {
    view: 'oblique',
    of: 2,
    scale: { metres_per_px: [1.2, 2.4], source: 'height' },
    says: ['No lens was said: the frame is laid flat as through a 70° lens.'],
    searched: { turns: 72, scales: 9, places: 4000 },
    scales: [1.2, 1.8, 2.4],
    heat: { bounds: [45, 6, 45.01, 6.02], width: 4, height: 1, score: b64([254, 200, 100, 255]), turn: b64([106, 0, 0, 255]), scale: b64([1, 0, 0, 255]) },
    levels: [{ against: 0, found: 2, places: 1 }],
    spots: [
      spot(),
      spot({
        lat: 45.2,
        turn: 30,
        found: 1,
        against: 1,
        elements: [
          { id: 'e1', kind: 'road', state: 'found', off_m: 3, fit: 0.8, origin: '' },
          { id: 'e2', kind: 'buildings', state: 'against', covered: 0.1, fit: 0.1, origin: '' },
        ],
      }),
    ],
    dropped: [],
    unloaded: ['field'],
    thin: [],
    credits: [],
    missing: [],
    took_s: 3.2,
  };
  const onlookcloser = vi.fn();

  it('reads its heat as levels of fit against the best place here', () => {
    show({ result: ABOVE, clues: ELEMENTS });
    const lines = [...document.querySelectorAll('.lr-levels li')].map((li) => li.textContent.trim());
    expect(lines).toEqual(['1 place fits about as well as the best', '1 fits a little less well', '1 others, not drawn']);
    expect([...document.querySelectorAll('.lr-swatch')].map((one) => one.classList.contains('hollow'))).toEqual([false, true, true]);
    expect(text()).toContain('Fit against the best place here, not a probability.');
    expect(document.querySelector('.lr-levels').textContent).not.toMatch(/probab(?!ility\.)|likel|chance/i);
  });

  it('says its scale, what it says, and the kinds not loaded, quietly', () => {
    show({ result: { ...ABOVE, dropped: ['e3'] }, clues: ELEMENTS });
    const notes = [...document.querySelectorAll('.lr-above')];
    expect(notes.map((note) => note.textContent)).toEqual([
      'Searched 1.2 m/px to 2.4 m/px, from the height.',
      'No lens was said: the frame is laid flat as through a 70° lens.',
      'The field lies past the horizon: left out.',
      "Fields weren't loaded for this area: load the map data again.",
    ]);
    expect(notes.every((note) => note.classList.contains('quiet'))).toBe(true);
  });

  it('heads each spot by its turn, its scale and the height it gives, and names what is against it', () => {
    show({ result: ABOVE, clues: ELEMENTS });
    const heads = [...document.querySelectorAll('.sc-head strong')].map((one) => one.textContent);
    expect(heads).toEqual(['Top faces 212° SW · 1.4 m/px (≈ 180 m high) · 2 of 2 found', 'Top faces 30° NE · 1.4 m/px (≈ 180 m high) · 1 of 2 found']);
    expect([...document.querySelectorAll('.sc-against')].map((one) => one.textContent)).toEqual(['Nothing against', 'Against: the building']);
  });

  it('opens a spot on each element traced, how it fits there, the one not loaded said so', () => {
    show({ result: ABOVE, clues: ELEMENTS, selected: 's:1' });
    const rows = [...document.querySelectorAll('.sc-body .sc-clues li')];
    expect(rows.map((row) => row.querySelector('.sc-name').textContent)).toEqual(['The road', 'The building', 'The field']);
    expect(rows.map((row) => row.className.split(' ').find((name) => ['found', 'against', 'unknown', 'out'].includes(name)))).toEqual(['found', 'against', 'out']);
    expect(rows[0].querySelector('small').textContent).toBe('On the map’s road, 3 m off on average');
    expect(rows[1].querySelector('small').textContent).toBe('10% of it on the map’s footprints');
    expect(rows[2].querySelector('.sc-mark').getAttribute('aria-label')).toBe('Not read');
    expect(rows[2].textContent).toContain('Not loaded for this area');
    // no plan to lay from above
    expect(buttons('Lay the plan here')).toHaveLength(0);
  });

  it('says on a spot which junctions of the trace the map has there, and what more holds against it', () => {
    const lines = [{ id: 'e1', kind: 'road', shape: { kind: 'line', points: [[0.1, 0.5], [0.9, 0.5]] } }, { id: 'e4', kind: 'road', shape: { kind: 'line', points: [[0.5, 0.1], [0.5, 0.9]] } }];
    const junctioned = {
      ...ABOVE,
      junctions: [{ id: 'e1+e4', kind: 'cross', at: [0.5, 0.5], elements: ['e1', 'e4'] }],
      spots: [spot({ junctions: { found: 1, of: 1, each: [{ id: 'e1+e4', state: 'found' }] }, against_more: 1, untraced: { roads_m: 120, buildings: 3 } })],
    };
    show({ result: junctioned, clues: lines, selected: 's:0' });
    expect(document.querySelector('.sc-head strong').textContent).toBe('Top faces 212° SW · 1.4 m/px (≈ 180 m high) · 2 of 2 found · 1 of 1 junction found');
    const rows = [...document.querySelectorAll('.sc-body .sc-clues li')];
    expect(rows.at(-1).querySelector('.sc-name').textContent).toBe('Crossroads of the first road and the second road');
    expect(rows.at(-1).classList.contains('found')).toBe(true);
    expect(document.querySelector('.sc-untraced').textContent).toBe('Untraced on the map here: 120 m of road, 3 buildings');
  });

  it('lists a vehicle traced at a spot as giving the scale, quietly', () => {
    const withCar = [...ELEMENTS, { id: 'e4', kind: 'vehicle', shape: { kind: 'polygon', points: [[0.5, 0.5], [0.52, 0.5], [0.52, 0.51]] } }];
    show({ result: { ...ABOVE, says: ['The buildings and vehicles traced narrow it.'] }, clues: withCar, selected: 's:0' });
    const row = [...document.querySelectorAll('.sc-body .sc-clues li')].at(-1);
    expect(row.querySelector('.sc-name').textContent).toBe('The vehicle');
    expect(row.querySelector('small').textContent).toBe('Gives the scale');
    expect(row.querySelector('.sc-mark').getAttribute('aria-label')).toBe('Gives the scale');
    expect(row.querySelector('.sc-mark').textContent.trim()).toBe('–');
    expect(text()).toContain('The buildings and vehicles traced narrow it.');
  });

  it('looks closer at the best spots, and at one, whatever the map can tell', () => {
    show({ result: ABOVE, clues: ELEMENTS, onlookcloser });
    document.querySelector('.lr-closer').click();
    expect(onlookcloser).toHaveBeenLastCalledWith(ABOVE.spots);
    unmount(live);
    document.body.innerHTML = '';
    show({ result: ABOVE, clues: ELEMENTS, onlookcloser, selected: 's:0' });
    const closer = [...document.querySelectorAll('.sc-acts .btn')].find((one) => one.textContent.trim() === 'Look closer');
    expect(closer.title).toBe('Lay the frame on the imagery here to compare');
    closer.click();
    expect(onlookcloser).toHaveBeenLastCalledWith([ABOVE.spots[0]]);
  });

  it('opens the frame read where the heat was clicked first, apart from the spots, and lets it go on a press', () => {
    const here = spot({ lat: 45.15, turn: 200, here: { lat: 45.1501, lon: 6.5679 } });
    show({ result: { ...ABOVE, here }, clues: ELEMENTS, selected: 'h:45.1501000,6.5679000', onlookcloser });
    const card = document.querySelector('.lr-here .sc');
    expect(card.classList.contains('on')).toBe(true);
    expect(card.querySelector('.sc-here').textContent).toBe('Read where you clicked');
    expect(card.querySelector('.sc-head strong').textContent).toBe('Top faces 200° S · 1.4 m/px (≈ 180 m high) · 2 of 2 found');
    expect(card.querySelectorAll('.sc-clues li')).toHaveLength(3);
    // no spot of the list is open with it
    expect(document.querySelectorAll('.lr-spots:not(.lr-here) .sc.on')).toHaveLength(0);
    [...card.querySelectorAll('.sc-acts .btn')].find((one) => one.textContent.trim() === 'Look closer').click();
    expect(onlookcloser).toHaveBeenLastCalledWith([here]);
    card.querySelector('.sc-head').click();
    expect(onselect).toHaveBeenLastCalledWith(null);
  });

  it('says what the map holds in a patch traced empty, clear or against, never found', () => {
    const patched = [...ELEMENTS.slice(0, 2), { id: 'z1', kind: 'empty', none: 'buildings', shape: { kind: 'polygon', points: [[0.7, 0.7], [0.9, 0.7], [0.9, 0.9]] } }];
    const result = {
      ...ABOVE,
      unloaded: [],
      spots: [spot({ empty: [{ id: 'z1', state: 'clear', buildings: 0, roads_m: 0 }] }), spot({ lat: 45.3, empty: [{ id: 'z1', state: 'against', buildings: 3, roads_m: 0 }], against_more: 1 })],
    };
    show({ result, clues: patched, selected: 's:0' });
    const row = [...document.querySelectorAll('.sc-body .sc-clues li')].at(-1);
    expect(row.querySelector('.sc-name').textContent).toBe('The empty patch');
    expect(row.classList.contains('clear')).toBe(true);
    expect(row.querySelector('.sc-mark').getAttribute('aria-label')).toBe('Clear on the map');
    expect(row.querySelector('small').textContent).toBe('No building on the map here');
    // the heading counts what was found of the things traced, the patch apart
    expect(document.querySelector('.sc-head strong').textContent).toContain('2 of 2 found');
    expect([...document.querySelectorAll('.sc-against')].map((one) => one.textContent)).toEqual(['Nothing against', 'Against: the empty patch']);
  });

  it('says so when no place fits the layout', () => {
    show({ result: { ...ABOVE, spots: [] }, clues: ELEMENTS });
    expect(text()).toContain('No place fits the layout: check the scale, or widen the area.');
  });
});
