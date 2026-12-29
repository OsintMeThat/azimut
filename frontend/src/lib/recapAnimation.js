/**
 * The recap map as a short video: the country, one flight down, the places one after the
 * other in the video's order with a passage of their own footage, then the map itself.
 *
 * It is the still (`lib/recapMap.js`) seen at each moment of a timeline
 * (`recap/timeline.js`): laid out once, on its final view, so nothing moves about under
 * the words, and its last picture is the still, drawn by the same call. The way down is
 * `recap/flight.js`'s.
 *
 * It is made as a Map plate's video is: the frames of each movement and the picture each
 * beat holds are drawn here one at a time and sent as they come (`stagedPictures`), then
 * the app makes the MP4 and runs the clips in their boxes, read from the case's own video.
 * A single canvas is drawn over and over, so a long one takes no more memory than a short
 * one.
 *
 * Loaded when an animation is asked for, never with the composer.
 */
import { release } from './plate/exportPlate.js';
import { drawPictureFrame } from './recap/draw.js';
import { approach, drawFlight, loadFlight } from './recap/flight.js';
import { loadFrame } from './recap/footage.js';
import { defaultCanvas, heed } from './recap/ground.js';
import { FPS, playedPart, recapTimeline, stageAt } from './recap/timeline.js';
import { MAP_HEIGHT, MAP_TYPE, MAP_WIDTH, encode, prepareRecapMap } from './recapMap.js';

/** How every frame is written, moving or held: a flat colour written two ways comes out as two, and blinks. */
const QUALITY = 0.94;
/** How far before its end a passage's last frame is read, in seconds: at it, some videos hold none. */
const LAST_FRAME = 0.06;

/** A length in frames as the server plays it, in seconds, never rounded up to one frame more. */
const secondsOf = (frames) => Math.floor((frames * 1000) / FPS) / 1000;

/** A picture's box in whole even pixels, as the encoder wants them, the hair it gains under the picture's own frame. */
export function clipBox({ x, y, w, h }) {
  const [left, top] = [x, y].map((one) => Math.floor(one / 2) * 2);
  const [right, bottom] = [x + w, y + h].map((one) => Math.ceil(one / 2) * 2);
  return [left, top, right - left, bottom - top];
}

/**
 * Draws the animation of `places` and sends its pictures: `pictures.add(series, blob)`
 * and `pictures.count(series)` as `stagedPictures` answers them. Answers the `beats` that
 * play them and how long they run, `{ beats, seconds }`.
 *
 * - `places`, `options` and the rest of `deps`: `recapMap.prepareRecapMap`'s.
 * - `video` its case path, `length` how long it runs, in seconds when known; `frame(time)`
 *   a frame of it decoded.
 * - `say(words, done, total)`: what it is doing, and how many frames are drawn.
 * - `signal`: stops it, at the next tile or the next frame.
 *
 * A place whose proof hides something of its footage (`held`) keeps its own picture, still:
 * the thing hidden moves in the video, and nothing would hide it there.
 */
export async function animateRecapMap(places, options, {
  pictures, video, length = null, caseId = '', frame = (time) => loadFrame(caseId, video, time), say = () => {}, signal = undefined,
  makeCanvas = defaultCanvas, loadTile = null, ...deps
}) {
  const size = { width: MAP_WIDTH, height: MAP_HEIGHT };
  say('Loading the map…');
  const map = await prepareRecapMap(places, options, { ...deps, ...size, loadTile, makeCanvas, signal });
  heed(signal);
  const { plan, background, world } = map;
  const scenes = plan.kind === 'scenes';
  const way = approach(world, map.places, plan.view);
  // a hole in the ground is no picture to post, as for the still; one in the way down only takes the flight away
  if (map.missing) throw new Error(`${map.missing} of its ${map.asked} tiles did not load`);
  const pages = way ? (await loadFlight(way, background, { loadTile, maxZoom: map.depth, final: map.ground, makeCanvas, signal })).pages : [];
  heed(signal);
  const timeline = recapTimeline(plan.dots.map((one) => one.number).sort((a, b) => a - b), { scenes, country: !!way });
  const total = timeline.beats.reduce((sum, beat) => sum + beat.tween, 0) + timeline.beats.length;
  const canvas = makeCanvas(size.width, size.height);
  const soft = way ? makeCanvas(size.width, size.height) : null;
  const ctx = canvas.getContext('2d');
  // the frame of the video each playing picture shows: the first of its passage, then the last
  const playing = new Map();
  let drawn = 0;

  const paint = async (stage) => {
    heed(signal);
    ctx.setTransform(1, 0, 0, 1, 0, 0);
    ctx.globalAlpha = 1;
    const flying = way && stage.fly < 1;
    if (flying) drawFlight(ctx, way, stage, { world, background, pages, soft, taken: map.taken });
    map.paint(ctx, { stage, playing, ...(flying ? { ground: null } : {}) });
    drawn += 1;
    return encode(canvas, MAP_TYPE, QUALITY);
  };

  try {
    const beats = [];
    let ended = [];
    for (const [index, beat] of timeline.beats.entries()) {
      const words = saidOf(beat, timeline.beats, index);
      say(words, drawn, total);
      const held = secondsOf(beat.hold);
      const clips = [];
      if (scenes) {
        for (const number of beat.places) {
          const box = plan.pictures.find((one) => one.number === number)?.box;
          const place = map.places.find((one) => one.number === number);
          const part = box && video && !place?.held ? playedPart(place?.moment, held, length) : null;
          if (!part) continue;
          clips.push({ number, src: video, start: part[0], end: part[1], box: clipBox(box), fit: 'cover' });
          playing.set(number, await frame(part[0]).catch((error) => { throw new Error(`the video could not be read (${error.message})`); }));
          heed(signal);
        }
      }
      const first = pictures.count('tweens');
      for (let i = 1; i <= beat.tween; i += 1) {
        await pictures.add('tweens', await paint(stageAt(timeline, index, i / beat.tween)));
        if (i % 6 === 0) say(words, drawn, total);
      }
      // a picture whose passage has played shows its own again, and its frame can go
      for (const number of ended) {
        playing.get(number)?.close?.();
        playing.delete(number);
      }
      await pictures.add('frames', await paint(stageAt(timeline, index)));
      let over = null;
      if (clips.length) {
        over = pictures.count('overs');
        await pictures.add('overs', await overClips(plan, clips, { makeCanvas, size, background }));
        // the frame each passage ends on, for its own picture to come back over
        for (const { number, end } of clips) {
          const last = await frame(end - LAST_FRAME).catch(() => null);
          playing.get(number)?.close?.();
          if (last) playing.set(number, last); else playing.delete(number);
        }
      }
      beats.push({
        seconds: held,
        ...(beat.tween ? { tween: [first, beat.tween] } : {}),
        ...(clips.length ? { clips: clips.map(({ number, ...clip }) => clip), over } : {}),
      });
      ended = clips.map((one) => one.number);
    }
    say('Making the video…', total, total);
    return { beats, seconds: timeline.seconds };
  } finally {
    for (const one of playing.values()) one?.close?.();
    release(canvas, soft, map.ground, ...map.loupes, ...pages.map((one) => one.canvas));
  }
}

/** What the composer reads while a beat is drawn. */
function saidOf(beat, beats, index) {
  if (beat.kind === 'country') return 'Drawing the country…';
  if (beat.kind === 'flight') return 'Drawing the way down…';
  if (beat.kind !== 'place') return 'Drawing the map…';
  const list = beats.filter((one) => one.kind === 'place');
  return `Drawing place ${list.indexOf(beats[index]) + 1} of ${list.length}…`;
}

/** What stands over the clips of a beat, see-through everywhere else: their pictures' own frames. */
async function overClips(plan, clips, { makeCanvas, size, background }) {
  const canvas = makeCanvas(size.width, size.height);
  const ctx = canvas.getContext('2d');
  for (const { number } of clips) drawPictureFrame(ctx, plan.pictures.find((one) => one.number === number), background);
  const blob = await encode(canvas, 'image/png');
  release(canvas);
  return blob;
}
