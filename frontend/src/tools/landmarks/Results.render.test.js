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
    expect(rows.every((row) => row.classList.contains('ok'))).toBe(true);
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

  it('marks a clue not found with a dash, and says why', () => {
    show({ selected: 's:1' });
    const rows = [...document.querySelectorAll('.sc-body .sc-clues li')];
    expect(rows[0].classList.contains('ok')).toBe(true);
    expect(rows[2].classList.contains('ok')).toBe(false);
    expect(rows[2].querySelector('.sc-mark').textContent.trim()).toBe('–');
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
    expect(text()).toContain('No place stands out: check the bands and the sides, or widen the area.');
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
