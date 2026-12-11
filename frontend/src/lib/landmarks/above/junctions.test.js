import { describe, expect, it } from 'vitest';
import { cleanSaid, frameJunctions, joinedEnds, junctionId, junctionTitle, MEET_SHARE, nextWord, SAID_MAX, saidFor, withWord } from './junctions.js';

const FRAME = { width: 1000, height: 750 };
/** A line traced on the frame, in shares. */
const line = (id, points, extra = {}) => ({ id, kind: 'road', form: 'line', how: 'frame', trace: { photo: points }, ...extra });

describe('where the lines traced from above meet', () => {
  it('reads a T where an end stops within reach of another road, and a crossroads where two cross', () => {
    const main = line('e1', [[0.1, 0.5], [0.9, 0.5]]);
    // stops 10 px short of the main road: a T
    const side = line('e2', [[0.4, 0.1], [0.4, 0.5 - 10 / 750]]);
    const across = line('e3', [[0.7, 0.2], [0.7, 0.8]]);
    const found = frameJunctions([main, side, across], FRAME);
    expect(found.map((one) => [one.id, one.kind, one.state])).toEqual([
      ['e1+e2', 'T', 'auto'],
      ['e1+e3', 'cross', 'auto'],
    ]);
    expect(found[1].at[0]).toBeCloseTo(0.7, 3);
    expect(found[1].at[1]).toBeCloseTo(0.5, 3);
    expect(junctionId(['e3', 'e1'])).toBe('e1+e3');
  });

  it('meets lines of one kind only, never a line named by a tag, nor one switched off', () => {
    const road = line('e1', [[0.1, 0.5], [0.9, 0.5]]);
    const rail = line('e2', [[0.5, 0.1], [0.5, 0.9]], { kind: 'rail' });
    const track = line('e3', [[0.3, 0.1], [0.3, 0.9]], { tag: 'highway=track' });
    const off = line('e4', [[0.6, 0.1], [0.6, 0.9]], { off: true });
    expect(frameJunctions([road, rail, track, off], FRAME)).toEqual([]);
  });

  it('takes the analyst’s word: a junction said to pass stays to be pressed back, two lines said to meet meet', () => {
    const main = line('e1', [[0.1, 0.5], [0.9, 0.5]]);
    const across = line('e2', [[0.5, 0.2], [0.5, 0.8]]);
    // ends 60 px apart: no junction read, but said to meet
    const far = line('e3', [[0.95, 0.1], [0.95, 0.42]]);
    const said = [{ a: 'e2', b: 'e1', said: 'pass' }, { a: 'e3', b: 'e1', said: 'meet' }];
    const found = frameJunctions([main, across, far], FRAME, said);
    expect(found.map((one) => [one.id, one.state])).toEqual([
      ['e1+e2', 'pass'],
      ['e1+e3', 'meet'],
    ]);
    // the meeting said is where an end comes nearest the other line
    expect(found[1].at).toEqual([0.9, 0.5]);
  });

  it('offers an end that nearly reaches another line as a junction that may be', () => {
    const main = line('e1', [[0.1, 0.5], [0.9, 0.5]]);
    // 40 px short: past the reach (20 px), within four reaches
    const near = line('e2', [[0.4, 0.1], [0.4, 0.5 - 40 / 750]]);
    expect(frameJunctions([main, near], FRAME).map((one) => [one.id, one.state])).toEqual([['e1+e2', 'maybe']]);
    const far = line('e2', [[0.4, 0.1], [0.4, 0.2]]);
    expect(frameJunctions([main, far], FRAME)).toEqual([]);
  });

  it('turns a word over on a press: read or said to meet only passes, passing or maybe meets', () => {
    expect(['auto', 'meet', 'pass', 'maybe'].map(nextWord)).toEqual(['pass', 'pass', 'meet', 'meet']);
    const said = withWord([], { id: 'e1+e2', elements: ['e1', 'e2'] }, 'pass');
    expect(said).toEqual([{ a: 'e1', b: 'e2', said: 'pass' }]);
    expect(withWord(said, { id: 'e1+e2', elements: ['e1', 'e2'] }, 'meet')).toEqual([{ a: 'e1', b: 'e2', said: 'meet' }]);
    // a meeting of three is said of every pair of its lines
    expect(withWord(said, { id: 'e1+e2+e3', elements: ['e1', 'e2', 'e3'] }, 'meet')).toEqual([
      { a: 'e1', b: 'e2', said: 'meet' },
      { a: 'e1', b: 'e3', said: 'meet' },
      { a: 'e2', b: 'e3', said: 'meet' },
    ]);
  });

  it('reads lines whose ends meet at one place as one meeting of them all, said of every pair', () => {
    // a lane stops short of a crossing, a track goes on from there and another leaves it: one T of three
    const lane = line('lane', [[0.0, 0.44], [0.38, 0.49]]);
    const right = line('right', [[0.45, 0.5], [1.0, 0.47]]);
    const down = line('down', [[0.45, 0.52], [0.42, 0.97]]);
    const found = frameJunctions([lane, right, down], FRAME);
    expect(found.map((one) => [one.id, one.kind, one.state])).toEqual([['down+lane+right', 'T', 'maybe']]);
    expect(found[0].at[0]).toBeGreaterThan(0.38);
    expect(found[0].at[0]).toBeLessThan(0.46);
    const said = withWord([], found[0], nextWord(found[0].state));
    expect(said).toHaveLength(3);
    expect(frameJunctions([lane, right, down], FRAME, said).map((one) => [one.id, one.state])).toEqual([['down+lane+right', 'meet']]);
    // one pair said to pass, and the meeting passes
    const passing = withWord(said, { elements: ['down', 'right'] }, 'pass');
    expect(frameJunctions([lane, right, down], FRAME, passing).map((one) => one.state)).toEqual(['pass']);
  });

  it('names two crossings of the same two roads apart, left to right, a word said of the pair', () => {
    const straight = line('e1', [[0.1, 0.5], [0.9, 0.5]]);
    // a winding road crossing it twice
    const winding = line('e2', [[0.2, 0.2], [0.3, 0.8], [0.5, 0.2]]);
    const found = frameJunctions([straight, winding], FRAME);
    expect(found.map((one) => [one.id, one.kind])).toEqual([
      ['e1+e2', 'cross'],
      ['e1+e2#2', 'cross'],
    ]);
    expect(found[0].at[0]).toBeLessThan(found[1].at[0]);
    // the word is the pair's: both crossings take it
    const said = withWord([], found[1], 'pass');
    expect(said).toEqual([{ a: 'e1', b: 'e2', said: 'pass' }]);
    expect(frameJunctions([straight, winding], FRAME, said).map((one) => one.state)).toEqual(['pass', 'pass']);
  });

  it('offers nothing where one road traced in two strokes goes on, and still offers a corner', () => {
    const first = line('e1', [[0.1, 0.5], [0.5, 0.5]]);
    // 10 px on, the same way
    const on = line('e2', [[0.51, 0.5], [0.9, 0.51]]);
    expect(frameJunctions([first, on], FRAME)).toEqual([]);
    // turning down from the end: an L, offered
    const down = line('e2', [[0.51, 0.5], [0.51, 0.9]]);
    expect(frameJunctions([first, down], FRAME).map((one) => [one.id, one.state])).toEqual([['e1+e2', 'maybe']]);
  });

  it('asks the search with no more words than the route takes', () => {
    const elements = Array.from({ length: 16 }, (_, i) => ({ id: `e${i + 1}` }));
    const words = elements.flatMap((a, i) => elements.slice(i + 1).map((b) => ({ a: a.id, b: b.id, said: 'pass' })));
    expect(words.length).toBeGreaterThan(SAID_MAX);
    expect(saidFor(words, elements)).toHaveLength(SAID_MAX);
  });

  it('keeps meetings apart that stand apart, even along one line', () => {
    // a road with a track stopping short of it at each end: two meetings, not one
    const road = line('road', [[0.1, 0.5], [0.9, 0.5]]);
    const west = line('west', [[0.15, 0.1], [0.15, 0.45]]);
    const east = line('east', [[0.85, 0.1], [0.85, 0.45]]);
    expect(frameJunctions([road, west, east], FRAME).map((one) => one.id)).toEqual(['road+west', 'east+road']);
  });

  it('keeps words that read, each pair once, and asks the search only about lines still traced', () => {
    expect(cleanSaid([{ a: 'e1', b: 'e2', said: 'meet' }, { a: 'e2', b: 'e1', said: 'pass' }, { a: 'e1', b: 'e1', said: 'meet' }, { a: 'bad id', b: 'e2', said: 'meet' }, { a: 'e3', b: 'e4', said: 'maybe' }])).toEqual([
      { a: 'e1', b: 'e2', said: 'pass' },
    ]);
    expect(saidFor([{ a: 'e1', b: 'e2', said: 'meet' }, { a: 'e1', b: 'e9', said: 'pass' }], [{ id: 'e1' }, { id: 'e2' }])).toEqual([{ a: 'e1', b: 'e2', said: 'meet' }]);
  });

  it('lays an end let go within reach of another line of its kind onto it, and no other end', () => {
    const main = line('e1', [[0.1, 0.5], [0.9, 0.5]]);
    const reach = MEET_SHARE * FRAME.width;
    const joined = joinedEnds([[0.4, 0.1], [0.4, 0.5 - (reach - 5) / 750]], 'road', [main], FRAME);
    expect(joined[0]).toEqual([0.4, 0.1]);
    expect(joined[1][1]).toBeCloseTo(0.5, 4);
    // too far, or another kind: as drawn
    expect(joinedEnds([[0.4, 0.1], [0.4, 0.4]], 'road', [main], FRAME)).toEqual([[0.4, 0.1], [0.4, 0.4]]);
    expect(joinedEnds([[0.4, 0.1], [0.4, 0.49]], 'rail', [main], FRAME)).toEqual([[0.4, 0.1], [0.4, 0.49]]);
  });

  it('says on its dot what it is and what a press does', () => {
    expect(junctionTitle({ kind: 'T', state: 'auto' })).toBe('A T junction: the map must have one here · press if they only pass');
    expect(junctionTitle({ kind: 'cross', state: 'pass' })).toBe('They only pass here: not a junction the map must have · press if they meet');
    expect(junctionTitle({ kind: 'T', state: 'maybe' })).toBe('An end nearly meets this line · press if they meet');
  });
});
