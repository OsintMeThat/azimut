/**
 * The recap map with its scenes: the map as the whole ground, a picture of each place
 * round it, tied to its spot by a line, its number and its time over it. Up to
 * `MOST_SCENES` places, past which the pictures would be too small to say anything.
 *
 * The pictures stand in two columns at the sides, or two rows at the top and the foot,
 * all one size, the shape of the video's frames (an upright one cut to 4:5, a wide one to
 * 16:9). Each layout is tried at the sizes that fit, the pictures shared out so their
 * lines are short and never cross, and the places framed in the ground left between.
 * A place with no picture keeps its dot and its label, as on the map alone.
 */
import { FRAME, MARGIN, PAGE, beads, crosses, grown, overlaps, through } from './page.js';
import { MAX_TILE_ZOOM } from './ground.js';
import { at, closest, dotBox, fitView, labelSize, layLabels, locatorIn, mainScale, pointersOn, scaleRoom, townsOn } from './layout.js';

export const MOST_SCENES = 6;
/** The shapes a picture is held between: 4:5 upright, 16:9 wide. */
const NARROWEST = 4 / 5;
const WIDEST = 16 / 9;
const GAP = 18;
/** The strip over each picture its number and its time stand in, clear of the footage and of any mark it carries. */
const TAB = 38;
/** The least ground left between the pictures. */
const LEAST_GROUND = Object.freeze({ w: 440, h: 300 });
const LOCATOR = Object.freeze({ w: 200, h: 158 });

/** The one shape every picture takes: the middle one of theirs, held to what the page takes. */
export function pictureShape(pictures) {
  const shapes = pictures.map((one) => one.width / one.height).filter((one) => one > 0 && Number.isFinite(one)).sort((a, b) => a - b);
  const middle = shapes.length ? shapes[Math.floor(shapes.length / 2)] : WIDEST;
  return Math.min(WIDEST, Math.max(NARROWEST, middle));
}

/** The free stretch along an edge, from `from` to `to`, between the furniture a band there meets. */
function stretch(band, furniture, upright) {
  let [from, to] = upright ? [MARGIN, PAGE.height - MARGIN] : [MARGIN, PAGE.width - MARGIN];
  const mid = (from + to) / 2;
  for (const box of furniture) {
    if (!overlaps(band, box, 10)) continue;
    const [start, end] = upright ? [box.y, box.y + box.h] : [box.x, box.x + box.w];
    if ((start + end) / 2 < mid) from = Math.max(from, end + 12); else to = Math.min(to, start - 12);
  }
  return [from, to];
}

/** `count` pictures `w` × `h` along one side, spread in the free stretch, or null when they do not fit. */
function band(side, count, w, h, furniture) {
  if (!count) return [];
  const upright = side === 'left' || side === 'right';
  const x = side === 'right' ? PAGE.width - MARGIN - w : MARGIN;
  // a row at the foot stands over whatever is written there
  const foot = Math.min(PAGE.height - MARGIN, ...furniture.filter((box) => box.y + box.h > PAGE.height - 34 && box.h < 60).map((box) => box.y - 10));
  const y = side === 'bottom' ? foot - h : MARGIN;
  const [from, to] = stretch(upright ? { x, y: 0, w, h: PAGE.height } : { x: 0, y, w: PAGE.width, h }, furniture, upright);
  const long = upright ? h : w;
  const needs = count * long + (count - 1) * GAP;
  if (needs > to - from) return null;
  // a little air between them when there is room for it, the lot in the middle
  const gap = count > 1 ? Math.min(GAP * 2.4, (to - from - count * long) / (count - 1)) : 0;
  const start = from + (to - from - (count * long + (count - 1) * gap)) / 2;
  return Array.from({ length: count }, (_, i) => (upright
    ? { x, y: start + i * (long + gap), w, h }
    : { x: start + i * (long + gap), y, w, h }));
}

/** Every way to share `n` pictures over two sides: how many on the first. */
const shares = (n) => Array.from({ length: n + 1 }, (_, i) => i);

/** Every choice of `count` of these places. */
function choices(list, count) {
  if (!count) return [[]];
  if (list.length < count) return [];
  const [first, ...rest] = list;
  return [...choices(rest, count - 1).map((one) => [first, ...one]), ...choices(rest, count)];
}

/** From a picture's near side to its place's dot, as short as it goes. */
function tieOf(box, side, [x, y]) {
  const inset = 16;
  const top = box.y + TAB;
  if (side === 'left' || side === 'right') return [[side === 'left' ? box.x + box.w : box.x, Math.min(Math.max(y, top + inset), box.y + box.h - inset)], [x, y]];
  return [[Math.min(Math.max(x, box.x + inset), box.x + box.w - inset), side === 'top' ? box.y + box.h : top], [x, y]];
}

const length = ([a, b]) => Math.hypot(a[0] - b[0], a[1] - b[1]);

/**
 * The map with its scenes. As `layout.mapPlan`, with `pictures`, each place's by its
 * number as `{ width, height }`; a place it does not hold has no picture.
 */
export function scenesPlan(places, {
  measure, pictures = new Map(), furniture = [], scaleRight = false, creditTop = 0, world = null, towns = [],
  depth = () => MAX_TILE_ZOOM, line = false,
}) {
  const shown = places.filter((one) => pictures.get(one.number)).slice(0, MOST_SCENES);
  const shape = pictureShape(shown.map((one) => pictures.get(one.number)));
  const held = [...furniture, scaleRoom({ scaleRight, creditTop })];
  const deepest = Math.min(closest(depth(places)), LONE_ZOOM(places));
  let best = null;
  for (const [first, second] of [['left', 'right'], ['top', 'bottom']]) {
    const upright = first === 'left';
    for (const count of shares(shown.length)) {
      let tried = 0;
      for (let w = 640; w >= 190 && tried < 4; w -= 14) {
        const h = Math.round(w / shape) + TAB;
        const bands = [band(first, count, w, h, held), band(second, shown.length - count, w, h, held)];
        if (bands.includes(null)) continue;
        const edge = (list, near) => (list.length ? near(list[0]) : 0);
        const room = upright
          ? { left: edge(bands[0], (box) => box.x + box.w), right: edge(bands[1], (box) => PAGE.width - box.x), top: 0, bottom: 0 }
          : { left: 0, right: 0, top: edge(bands[0], (box) => box.y + box.h), bottom: edge(bands[1], (box) => PAGE.height - box.y) };
        const free = { w: PAGE.width - room.left - room.right, h: PAGE.height - room.top - room.bottom };
        if (free.w < LEAST_GROUND.w || free.h < LEAST_GROUND.h) continue;
        tried += 1;
        // two or three places keep nearer the middle: spread to its edges, their lines only grow
        const air = places.length > 3 ? 0.07 : 0.17;
        const pad = { left: Math.max(64, free.w * air), right: Math.max(64, free.w * air), top: Math.max(60, free.h * air), bottom: Math.max(72, free.h * air) };
        const view = fitView(places, PAGE, Object.fromEntries(Object.entries(pad).map(([key, value]) => [key, room[key] + value])), deepest);
        const dots = new Map(places.map((one) => [one, at(view, one)]));
        const along = upright ? 1 : 0;
        const inOrder = (list) => [...list].sort((a, b) => dots.get(a)[along] - dots.get(b)[along] || a.number - b.number);
        for (const some of choices(shown, count)) {
          const laid = [
            ...inOrder(some).map((place, i) => ({ place, box: bands[0][i], side: first })),
            ...inOrder(shown.filter((one) => !some.includes(one))).map((place, i) => ({ place, box: bands[1][i], side: second })),
          ].map((one) => ({ ...one, tie: tieOf(one.box, one.side, dots.get(one.place)) }));
          let cost = -Math.min(0.36, (w * w * shown.length) / shape / (PAGE.width * PAGE.height)) * 4200 - view.zoom * 480;
          for (const one of laid) {
            cost += length(one.tie) * 0.35;
            for (const other of laid) {
              if (other === one) continue;
              if (crosses(...one.tie, ...other.tie)) cost += 900;
              if (through(...one.tie, grown(other.box, 4))) cost += 1500;
            }
            for (const place of places) if (place !== one.place && length([dots.get(place), dots.get(one.place)]) > 30 && through(...one.tie, dotBox(dots.get(place)))) cost += 500;
            for (const box of held) if (through(...one.tie, box)) cost += 400;
          }
          for (const dot of dots.values()) if (held.some((box) => overlaps(dotBox(dot), box, 6))) cost += 1500;
          if (!best || cost < best.cost) best = { cost, view, laid, dots };
        }
      }
    }
  }
  return laidOut(best ?? { view: fitView(places, PAGE, { left: 200, right: 200, top: 120, bottom: 130 }, deepest), laid: [] }, {
    places, measure, furniture, scaleRight, creditTop, world, towns, line,
  });
}

/** How close a map goes on one spot alone: about a kilometre across, for the ground round it to say something. */
const LONE_ZOOM = (places) => {
  const lat = places[0]?.lat ?? 0;
  return Math.log2((156543.03392 / 2) * Math.cos((lat * Math.PI) / 180) / 0.6);
};

/** The ground the pictures leave between their two bands. */
function groundLeft(laid) {
  const edge = (side, far, none) => laid.filter((one) => one.side === side).reduce((most, { box }) => far(most, box), none);
  const [x, y] = [edge('left', (most, box) => Math.max(most, box.x + box.w), 0), edge('top', (most, box) => Math.max(most, box.y + box.h), 0)];
  return {
    x, y,
    w: edge('right', (least, box) => Math.min(least, box.x), PAGE.width) - x, h: edge('bottom', (least, box) => Math.min(least, box.y), PAGE.height) - y,
  };
}

function laidOut({ view, laid }, { places, measure, furniture, scaleRight, creditTop, world, towns, line }) {
  const { scale, box: barBox } = mainScale(view, { scaleRight, creditTop });
  const boxes = laid.map((one) => one.box);
  const spots = places.map((one) => at(view, one));
  const dots = places.map((place, i) => ({ x: spots[i][0], y: spots[i][1], number: place.number, box: dotBox(spots[i]) }));
  const locatorBox = world ? cornerFor(LOCATOR, [...furniture, barBox, ...boxes], dots.map((one) => grown(one.box, 14)), laid.map((one) => one.tie)) : null;
  const pictures = laid.map(({ place, box, tie }) => {
    const whole = labelSize(measure, place.number, place.time);
    // a picture narrower than its time says its number alone
    const time = whole.w <= box.w ? place.time ?? '' : '';
    const { w, slip } = labelSize(measure, place.number, time);
    return {
      number: place.number, tie, box: { ...box, y: box.y + TAB, h: box.h - TAB },
      label: { box: { x: box.x - FRAME, y: box.y, w, h: TAB }, slip, number: String(place.number), time },
    };
  });
  const tied = new Set(laid.map((one) => one.place));
  const bare = places.filter((one) => !tied.has(one));
  const items = bare.map((place) => ({
    id: `place-${place.number}`, anchor: dots[places.indexOf(place)].box, ...labelSize(measure, place.number, place.time), number: String(place.number), time: place.time ?? '',
  }));
  const taken = [...furniture, barBox, ...boxes, ...(locatorBox ? [locatorBox] : [])];
  const placed = layLabels(items, {
    bounds: { x: 14, y: 14, w: PAGE.width - 28, h: PAGE.height - 28 },
    dots: dots.map((one) => ({ id: `place-${one.number}`, box: one.box })), taken, lines: laid.map((one) => one.tie),
  });
  const inOrder = [...places].sort((a, b) => a.number - b.number).map((one) => at(view, one));
  const covered = [...taken, ...placed.labels.map((one) => one.box), ...dots.map((one) => grown(one.box, 4)), ...laid.map((one) => one.tie).flatMap(beads)];
  const named = townsOn(view, towns, { taken: covered, measure });
  return {
    kind: 'scenes', view, dots, labels: placed.labels, pictures, loupes: [], scale, scaleBox: barBox, clear: placed.clear,
    line: line ? inOrder : null,
    towns: named,
    pointers: named.length ? [] : pointersOn(view, places, towns, { taken: covered, measure, ground: groundLeft(laid) }),
    locator: locatorBox ? locatorIn(locatorBox, { world, places, view }) : null,
  };
}

/** The free place for a box `size` along the page's edges, the one farthest from what the map shows, or null. */
function cornerFor({ w, h }, taken, dots, ties) {
  let best = null;
  for (let x = MARGIN; x + w <= PAGE.width - MARGIN; x += 12) {
    for (let y = MARGIN; y + h <= PAGE.height - MARGIN; y += 12) {
      const box = { x, y, w, h };
      if (taken.some((one) => overlaps(one, box, 14)) || dots.some((one) => overlaps(one, box, 10)) || ties.some((tie) => through(...tie, grown(box, 8)))) continue;
      const edge = Math.min(x - MARGIN, PAGE.width - MARGIN - x - w) * 0.6 + Math.min(y - MARGIN, PAGE.height - MARGIN - y - h);
      if (!best || edge < best.edge) best = { box, edge };
    }
  }
  return best?.box ?? null;
}
