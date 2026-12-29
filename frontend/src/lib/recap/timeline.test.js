import { describe, expect, it } from 'vitest';
import { FPS, MOST_SECONDS, playedPart, recapTimeline, stageAt } from './timeline.js';

/** The animated recap map's time: what comes when, how long it runs, and what each moment shows. */

const numbers = (count) => Array.from({ length: count }, (_, i) => i + 1);
const kinds = ({ beats }) => beats.map((one) => one.kind);
const secondsOf = ({ tween, hold }) => (tween + hold) / FPS;

describe('the order', () => {
  it('is the country, the flight, each place in the video\'s order, then the map', () => {
    const timeline = recapTimeline([2, 3, 5], { scenes: true });
    expect(kinds(timeline)).toEqual(['country', 'flight', 'place', 'place', 'place', 'last']);
    expect(timeline.beats.flatMap((one) => one.places)).toEqual([2, 3, 5]);
  });

  it('starts on the places\' ground with no country to start from', () => {
    expect(kinds(recapTimeline([1, 2], { country: false }))).toEqual(['area', 'place', 'place', 'last']);
  });
});

describe('the length', () => {
  it('gives a scene a second and a half to two and a half, and the map two seconds at the end', () => {
    for (let count = 1; count <= 6; count += 1) {
      const { beats, seconds } = recapTimeline(numbers(count), { scenes: true });
      for (const beat of beats.filter((one) => one.kind === 'place')) {
        expect(secondsOf(beat)).toBeGreaterThanOrEqual(1.6);
        expect(secondsOf(beat)).toBeLessThanOrEqual(2.4);
      }
      expect(beats.at(-1).hold / FPS).toBe(2);
      expect(seconds).toBeLessThanOrEqual(17);
    }
  });

  it('never passes twenty seconds, places landing a few at a time past what fits, none left out', () => {
    for (const scenes of [true, false]) {
      for (let count = 1; count <= 80; count += 1) {
        const { beats, seconds } = recapTimeline(numbers(count), { scenes });
        expect(seconds).toBeLessThanOrEqual(MOST_SECONDS);
        expect(beats.flatMap((one) => one.places)).toEqual(numbers(count));
        const runs = beats.filter((one) => one.kind === 'place').map((one) => one.places.length);
        expect(Math.max(...runs) - Math.min(...runs)).toBeLessThanOrEqual(1);
      }
    }
    expect(kinds(recapTimeline(numbers(20))).filter((one) => one === 'place')).toHaveLength(20);
  });
});

describe('a moment', () => {
  const timeline = recapTimeline([1, 2], { scenes: true });

  it('goes from the country alone to the places\' ground, and only ever forward', () => {
    const [start, landed] = [stageAt(timeline, 0, 0), stageAt(timeline, 0)];
    expect([start.fly, start.ground, start.spot, start.name, start.furniture]).toEqual([0, 0, 0, 1, 0]);
    expect(landed.spot).toBe(1);
    const flight = Array.from({ length: 61 }, (_, i) => stageAt(timeline, 1, i / 60));
    for (const part of ['fly', 'ground']) {
      flight.forEach((one, i) => { if (i) expect(one[part]).toBeGreaterThanOrEqual(flight[i - 1][part]); });
      expect([flight[0][part], flight.at(-1)[part]]).toEqual([0, 1]);
    }
    // the ground covers the drawn country before the camera is half way
    expect(flight[27].ground).toBe(1);
    expect(flight[27].fly).toBeLessThan(0.5);
    expect([flight.at(-1).spot, flight.at(-1).name, flight.at(-1).furniture]).toEqual([0, 0, 1]);
  });

  it('lands one place at a time, its own picture back once its passage has played', () => {
    expect(stageAt(timeline, 2, 0.5)).toMatchObject({ landed: { 1: 0.5, 2: 0 }, settled: { 1: 0, 2: 0 } });
    expect(stageAt(timeline, 3, 0.5)).toMatchObject({ landed: { 1: 1, 2: 0.5 }, settled: { 1: 0.5, 2: 0 } });
    expect(stageAt(timeline, 4, 0.5)).toMatchObject({ landed: { 1: 1, 2: 1 }, settled: { 1: 1, 2: 0.5 } });
  });

  it('ends on the map as it is without an animation, everything on it', () => {
    for (const [scenes, country] of [[true, true], [false, true], [true, false], [false, false]]) {
      const one = recapTimeline([1, 2, 3], { scenes, country });
      expect(stageAt(one, one.beats.length - 1)).toEqual({
        fly: 1, ground: 1, spot: 0, name: 0, furniture: 1, landed: { 1: 1, 2: 1, 3: 1 }, settled: { 1: 1, 2: 1, 3: 1 },
      });
    }
  });
});

describe('the passage a place plays', () => {
  it('runs from half a second into its moment, past the cut it opens on, never past its end nor the video\'s', () => {
    expect(playedPart({ start: 18, end: 49 }, 1.8)).toEqual([18.5, 20.3]);
    // less in when there is less to spare, and from its start when it is short
    expect(playedPart({ start: 18, end: 20 }, 1.8).map((one) => one.toFixed(3))).toEqual(['18.200', '20.000']);
    expect(playedPart({ start: 18, end: 19 }, 1.8)).toEqual([18, 19]);
    expect(playedPart({ start: 18, end: 49 }, 1.8, 19)).toEqual([18, 19]);
  });

  it('takes the end of the video for an instant at its very end, and plays none with no time', () => {
    expect(playedPart({ start: 60, end: null }, 2)).toEqual([60, 62]);
    expect(playedPart({ start: 60, end: null }, 2, 60.5)).toEqual([58.5, 60.5]);
    expect(playedPart(null, 2)).toBeNull();
    expect(playedPart({ start: 18, end: 18.05 }, 2)).toBeNull();
    expect(playedPart({ start: 70, end: 80 }, 2, 60)).toBeNull();
  });
});
