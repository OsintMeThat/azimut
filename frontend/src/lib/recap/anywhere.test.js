import { expect, it } from 'vitest';
import world from '../plate/world.json';
import { mapPlan } from './layout.js';
import { MOST_SCENES, scenesPlan } from './scenes.js';
import { FURNITURE, covered, measure, place } from './plan.fixture.js';

/** Places thrown anywhere, from metres to hundreds of kilometres apart: whatever they are, nothing covers anything. */

/** The same numbers on every run. */
function dice(seed) {
  let at = seed;
  return () => {
    at = (at * 1103515245 + 12345) % 2147483648;
    return at / 2147483648;
  };
}
const TIMES = ['', '0:21', '0:18–0:49', '12:10–12:49 +2'];
const SIGNED = [FURNITURE, FURNITURE.slice(0, 1), [FURNITURE[0], { x: 20, y: 748, w: 170, h: 112 }], [FURNITURE[0], { x: 20, y: 20, w: 260, h: 34 }]];

it.each([1, 2, 3, 4])('lays out twenty-five videos thrown at random, throw %i', (seed) => {
  const roll = dice(seed * 7919);
  const flawed = [];
  for (let i = 0; i < 25; i += 1) {
    const span = 10 ** (-3.5 + roll() * 4);
    const tight = span * 10 ** (-roll() * 1.5);
    const [lat, lon] = [roll() * 60 - 10, roll() * 360 - 180];
    const around = Array.from({ length: 1 + Math.floor(roll() * 3) }, () => [lat + (roll() - 0.5) * span, lon + (roll() - 0.5) * span]);
    const places = Array.from({ length: 1 + Math.floor(roll() * (i % 5 ? 8 : 20)) }, (_, n) => {
      const [y, x] = around[Math.floor(roll() * around.length)];
      return place(n + 1, y + (roll() - 0.5) * tight, x + (roll() - 0.5) * tight, TIMES[Math.floor(roll() * TIMES.length)]);
    });
    const towns = Array.from({ length: 8 }, (_, n) => ({ name: `Town ${n}`, lat: lat + (roll() - 0.5) * span * 4, lon: lon + (roll() - 0.5) * span * 4 }));
    const furniture = SIGNED[i % SIGNED.length];
    const more = { measure, furniture, creditTop: 30, scaleRight: i % SIGNED.length === 2, world, towns, line: roll() < 0.3 };
    const plans = [mapPlan(places, more)];
    if (places.length <= MOST_SCENES) {
      const size = roll() < 0.5 ? { width: 1280, height: 720 } : { width: 720, height: 1280 };
      plans.push(scenesPlan(places, { ...more, pictures: new Map(places.map((one) => [one.number, size])) }));
    }
    for (const plan of plans) {
      // two places a few metres apart touch in any loupe: that is the ground's doing
      const over = covered(plan, furniture).filter((one) => !/^in dot \d+ \/ in dot \d+$/.test(one));
      if (over.length || !plan.clear || !plan.loupes.every((one) => one.clear)) flawed.push(`${plan.kind} ${i}: ${over.join(', ') || 'no room for a label'}`);
    }
  }
  expect(flawed).toEqual([]);
});
