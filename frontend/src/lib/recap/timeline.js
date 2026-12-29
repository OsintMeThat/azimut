/**
 * The animated recap map's time, as plain data: what comes when, and how far each part
 * of the picture stands at any moment. Nothing here draws.
 *
 * **The order.** The country, its red dot landing; one flight down to the places' ground;
 * the places in the video's order, each its pin, its number and time, and on a map with
 * its scenes a passage of its own footage; then the whole map, exactly the picture the
 * thread carries without the animation, held long enough to be read.
 *
 * **Its length.** Around fourteen seconds: the time left once the way there and the end
 * are counted is shared out between the places, between a least and a most each, and
 * never past twenty seconds in all. Past what fits, pins land a few at a time.
 *
 * A beat is what Map plate's MP4 plays (`engine/mapplates.Beat`): `tween` frames of
 * movement drawn one by one, then one picture held `hold` frames, a clip running over it.
 */
import { TWEEN_FPS, ease } from '../plate/tween.js';
import { within } from './page.js';

export const FPS = TWEEN_FPS;
/** The longest an animation runs, and what one aims at, in seconds. */
export const MOST_SECONDS = 20;
const AIM = 14;

const COUNTRY = Object.freeze({ tween: 20, hold: 16 });
const FLIGHT = Object.freeze({ tween: 60, hold: 6 });
/** With no country to start from, the ground alone before the first pin. */
const AREA = Object.freeze({ tween: 0, hold: 24 });
const LAST = Object.freeze({ tween: 12, hold: 60 });
/** A place's landing, and the least and the most it takes in all, with a scene to play and without. */
const SCENE = Object.freeze({ land: 12, least: 48, most: 72 });
const PIN = Object.freeze({ land: 8, least: 14, most: 30 });

const framesOf = (list) => list.reduce((sum, one) => sum + one.tween + one.hold, 0);

/** `numbers` in `count` runs at most, as even as they go, the longer ones first. */
function runs(numbers, count) {
  const most = Math.min(numbers.length, count);
  let from = 0;
  return Array.from({ length: most }, (_, i) => {
    const to = from + Math.ceil((numbers.length - from) / (most - i));
    const run = numbers.slice(from, to);
    from = to;
    return run;
  });
}

/**
 * The beats of an animation of the places `numbers`, in the video's order: `{ beats,
 * seconds }`, each beat `{ kind, tween, hold, places }`, `kind` being `country`,
 * `flight`, `area`, `place` or `last`. `scenes`: the map carries a picture of each place;
 * `country`: there is a country to start from.
 */
export function recapTimeline(numbers, { scenes = false, country = true } = {}) {
  const lead = country ? [{ kind: 'country', ...COUNTRY }, { kind: 'flight', ...FLIGHT }] : [{ kind: 'area', ...AREA }];
  const last = { kind: 'last', ...LAST, tween: scenes ? LAST.tween : 0 };
  const spent = framesOf([...lead, last]);
  const { land, least, most } = scenes ? SCENE : PIN;
  const landings = runs(numbers, Math.floor((MOST_SECONDS * FPS - spent) / least));
  const each = Math.max(least, Math.min(most, Math.floor((AIM * FPS - spent) / Math.max(1, landings.length))));
  const beats = [...lead, ...landings.map((places) => ({ kind: 'place', tween: land, hold: each - land, places })), last]
    .map((beat) => ({ places: [], ...beat }));
  return { beats, seconds: framesOf(beats) / FPS };
}

/**
 * How the picture stands `k` of the way through the movement of a beat (1, its end, is
 * the picture held after it), for `draw.drawPlan` and `flight.js`:
 *
 * - `fly`: how far down the flight, 0 over the country and 1 on the places' ground;
 *   `ground`: how much of the background's own tiles shows over the drawn country;
 *   `spot`: how much of the country's own dot shows, `name` of its name;
 * - `furniture`: how much of the towns, the scale and the locator shows;
 * - `landed`: how far each place has landed, by its number;
 * - `settled`: how much of each place's own picture shows, over the frame its passage
 *   starts on while it lands and the one it ended on once it has played.
 */
export function stageAt({ beats }, index, k = 1) {
  const { kind } = beats[index];
  const landed = {};
  const settled = {};
  beats.forEach((beat, i) => beat.places.forEach((number) => {
    landed[number] = i < index ? 1 : i === index ? k : 0;
    settled[number] = i < index - 1 ? 1 : i === index - 1 ? k : 0;
  }));
  const flying = kind === 'flight';
  return {
    fly: kind === 'country' ? 0 : flying ? ease(k) : 1,
    ground: kind === 'country' ? 0 : flying ? ease(Math.min(1, k / 0.45)) : 1,
    spot: kind === 'country' ? within(k, 0.3, 1) : flying ? 1 - within(k, 0.72, 0.94) : 0,
    name: kind === 'country' ? 1 : flying ? 1 - within(k, 0.1, 0.36) : 0,
    furniture: kind === 'country' ? 0 : flying ? within(k, 0.8, 1) : 1,
    landed,
    settled,
  };
}

/** How far into its moment a passage starts, in seconds: footage often opens a scene on a transition. */
const LEAD = 0.5;

/**
 * The passage of the video a place plays for `seconds`, `[from, to]`, or null for none:
 * from a little into its first moment, or from its start when it is short, never past where
 * it ends nor past the video's. A passage shorter than its time holds its last frame.
 */
export function playedPart(moment, seconds, length = null) {
  if (!Number.isFinite(moment?.start)) return null;
  const last = Number.isFinite(length) && length > 0 ? length : Infinity;
  const whole = Number.isFinite(moment.end) && moment.end > moment.start;
  const end = Math.min(whole ? moment.end : Infinity, last);
  // an instant at the very end of the video is played up to
  const from = whole ? Math.max(moment.start, Math.min(moment.start + LEAD, end - seconds)) : Math.max(0, Math.min(moment.start, last - seconds));
  const to = Math.min(from + seconds, end);
  return to - from >= 0.2 ? [from, to] : null;
}
