/**
 * The recap map laid out, before anything is drawn: what stands where on the page, as
 * plain data. `mapPlan` lays out the map alone, `scenesPlan` the map with a picture of
 * each place round it (`scenes.js`); `draw.js` draws either.
 *
 * **The map.** Every place is a small dot on its exact spot and a label beside it, its
 * number and its time. Places too near one another to be told apart are a group: their
 * spot is outlined on the map with their numbers, and a loupe in a free corner shows
 * them on their own closer ground, linked to the outline. Two loupes at most, for the
 * groups of the most places; the places of a further group keep their own labels, on
 * leaders where they crowd. A group the imagery cannot show any closer has no loupe
 * either.
 *
 * **The search.** The frame, the loupes and the locator depend on one another: a corner
 * is free only once the places are framed. So each arrangement of them is tried, the
 * places framed in what it leaves, and the cheapest kept: nothing covered first, the
 * places as large as they go next. All of it is pure and answers the same for the same
 * places, and every step takes a view, so a map at any moment of a flight can be laid out
 * the same way.
 *
 * **A crowd.** Past `CROWD` places a map says their numbers alone, `#scenes` having every
 * time, and lays its labels out in the cheapest arrangement only, so a preview never waits.
 */
import { distance, fromWorld, project, scaleBar, toWorld } from '../plate/geo.js';
import { MARGIN, PAGE, TYPE, beads, crosses, grown, middle, overlaps, shared, through } from './page.js';
import { MAX_TILE_ZOOM } from './ground.js';
import { CROWD, placeLabels } from './labels.js';
import { between, locate, locatorRegion } from './locator.js';

/** A place's dot, its white ring counted, and the least outline of a group's spot. */
export const DOT = 22;
const LEAST_SPOT = 40;
/** Two dots nearer than this, in pixels, are one group. */
const TOGETHER = 56;
/** How much closer a loupe must show its places to be worth its room, in zooms. */
const WORTH = 1.4;
const MOST_LOUPES = 2;
/** How far past the imagery's own pixels a map or a loupe may go, in zooms: a slight magnifying. */
const PAST = 0.6;

/** What the framing keeps clear round the places, in pixels: a label's length at the sides. */
const ROOM = Object.freeze({ left: 130, right: 130, top: 100, bottom: 110 });
const LABEL = Object.freeze({ h: 38, pad: 9 });
/** Between a label's number and its time. */
export const TIME_GAP = 9;
const LOCATOR = Object.freeze({ w: 236, h: 188 });

const world0 = (point) => toWorld([point.lon, point.lat], 0);

/** Places as world pixels at zoom 0, across the 180th meridian when that is the short way. */
function unwrapped(points) {
  const world = points.map(world0);
  const xs = world.map(([x]) => x).sort((a, b) => a - b);
  let [gap, from] = [xs[0] + 512 - xs.at(-1), xs[0]];
  for (let i = 1; i < xs.length; i += 1) if (xs[i] - xs[i - 1] > gap) [gap, from] = [xs[i] - xs[i - 1], xs[i]];
  return world.map(([x, y]) => [x < from ? x + 512 : x, y]);
}

const wrapped = (lon) => ((((lon + 180) % 360) + 360) % 360) - 180;

/** The box places take at zoom 0, worked out once for a list framed in many ways. */
const extents = new WeakMap();
function extentOf(points) {
  if (!extents.has(points)) {
    const world = unwrapped(points);
    const [xs, ys] = [world.map(([x]) => x), world.map(([, y]) => y)];
    extents.set(points, [Math.min(...xs), Math.max(...xs), Math.min(...ys), Math.max(...ys)]);
  }
  return extents.get(points);
}

/**
 * The view that frames `points` inside `room`, the margins `{ left, top, right, bottom }`
 * of a frame, no closer than `maxZoom`.
 */
export function fitView(points, frame, room, maxZoom) {
  const [x0, x1, y0, y1] = extentOf(points);
  const w = Math.max(1, frame.width - room.left - room.right);
  const h = Math.max(1, frame.height - room.top - room.bottom);
  const zoom = Math.min(maxZoom, Math.log2(Math.min(w / Math.max(x1 - x0, 1e-12), h / Math.max(y1 - y0, 1e-12))));
  const scale = 2 ** zoom;
  // the room's middle stands off the frame's by half the difference of its margins
  const [lon, lat] = fromWorld([(x0 + x1) / 2 - (room.left - room.right) / 2 / scale, (y0 + y1) / 2 - (room.top - room.bottom) / 2 / scale], 0);
  return { lon: wrapped(lon), lat, zoom, bearing: 0 };
}

/** The closest view the imagery holds pixels for, its depth a tile zoom. */
export const closest = (depth = MAX_TILE_ZOOM) => depth - 1 + PAST;

/** What names a group of places, for what is found out about its ground. */
export const groupKey = (places) => places.map((one) => one.number).join();

/** The widest two places of a list stand apart, in metres. */
export function spreadOf(places) {
  let most = 0;
  for (const a of places) for (const b of places) most = Math.max(most, distance([a.lon, a.lat], [b.lon, b.lat]));
  return most;
}

/** The middle of some places, `[lon, lat]`: what a pointer's distance is counted from. */
export const middleOf = (places) => between(places.map((one) => [one.lon, one.lat]));

const at = (view, place, frame = PAGE) => project(view, frame, [place.lon, place.lat]);
const dotBox = ([x, y], size = DOT) => ({ x: x - size / 2, y: y - size / 2, w: size, h: size });

/** The places in groups that stand together on this view, each in the video's order. */
export function together(places, view, frame = PAGE) {
  const spots = places.map((one) => at(view, one, frame));
  const groups = places.map((_, i) => i);
  const root = (i) => (groups[i] === i ? i : root(groups[i]));
  for (let i = 0; i < places.length; i += 1) {
    for (let j = i + 1; j < places.length; j += 1) {
      if (Math.hypot(spots[i][0] - spots[j][0], spots[i][1] - spots[j][1]) < TOGETHER) groups[root(j)] = root(i);
    }
  }
  const out = new Map();
  places.forEach((place, i) => out.set(root(i), [...(out.get(root(i)) ?? []), place]));
  return [...out.values()];
}

/** The numbers of a group on one label: `2 · 3 · 4`, a longer run as its ends, `4–11`. */
export function groupWords(places) {
  const numbers = places.map((one) => one.number).sort((a, b) => a - b);
  const run = numbers.every((n, i) => i === 0 || n === numbers[i - 1] + 1);
  if (run && numbers.length > 4) return `${numbers[0]}–${numbers.at(-1)}`;
  if (numbers.length <= 6) return numbers.join(' · ');
  return `${numbers.slice(0, 5).join(' · ')} +${numbers.length - 5}`;
}

/** A label's size: the slip its number stands on, never narrower than it is tall, and the time beside it. */
export function labelSize(measure, number, time = '') {
  const slip = Math.max(LABEL.h, Math.ceil(measure(String(number), TYPE.number) + LABEL.pad * 2));
  return { w: slip + (time ? Math.ceil(TIME_GAP + measure(time, TYPE.time)) + 3 : 0), h: LABEL.h, slip };
}

/** The scale bar for a view in a corner of `frame`, `most` pixels at the longest: `{ x, y, length, label }`, `y` its line. */
function scaleIn(view, frame, { most = 170, right = false, margin = MARGIN, lift = 0 } = {}) {
  const bar = scaleBar(view, most);
  return {
    x: frame.x + (right ? frame.w - margin - bar.pixels : margin),
    y: frame.y + frame.h - margin - lift,
    length: bar.pixels,
    label: bar.label,
  };
}

/** The box a scale bar takes, its words over it. */
const scaleBox = (scale, words = 28) => ({ x: scale.x - 4, y: scale.y - words - 8, w: scale.length + 8, h: words + 14 });

/**
 * The places a box `w` × `h` can stand in the page: each corner and the middle of each
 * side, moved along the page's edge or up from it past the furniture it would cover.
 */
function slots(w, h, furniture) {
  const xs = [['left', MARGIN], ['centre', (PAGE.width - w) / 2], ['right', PAGE.width - MARGIN - w]];
  const ys = [['top', MARGIN], ['centre', (PAGE.height - h) / 2], ['bottom', PAGE.height - MARGIN - h]];
  const out = [];
  for (const [across, x] of xs) {
    for (const [down, y] of ys) {
      if (across === 'centre' && down === 'centre') continue;
      for (const along of [false, true]) {
        const box = { x, y, w, h };
        for (let step = 0; step < 6; step += 1) {
          const hit = furniture.find((one) => overlaps(box, one, 11));
          if (!hit) break;
          if (along) box.x = across === 'left' ? hit.x + hit.w + 12 : hit.x - 12 - w;
          else box.y = down === 'top' ? hit.y + hit.h + 12 : hit.y - 12 - h;
        }
        const fits = box.x >= MARGIN - 1 && box.y >= MARGIN - 1 && box.x + w <= PAGE.width - MARGIN + 1 && box.y + h <= PAGE.height - 8;
        if (!fits || furniture.some((one) => overlaps(box, one, 6))) continue;
        if (!out.some((one) => Math.hypot(one.box.x - box.x, one.box.y - box.y) < 30)) out.push({ box, across, down });
      }
    }
  }
  return out;
}

/** The framings an inset leaves: the whole page under it, or the page cut at its side. */
function cuts(slot) {
  const out = [{}];
  if (slot.across === 'left') out.push({ left: slot.box.x + slot.box.w });
  if (slot.across === 'right') out.push({ right: PAGE.width - slot.box.x });
  if (slot.down === 'top') out.push({ top: slot.box.y + slot.box.h });
  if (slot.down === 'bottom') out.push({ bottom: PAGE.height - slot.box.y });
  return out;
}

const roomWith = (room, ...taken) => {
  const out = { ...room };
  for (const cut of taken) for (const [key, value] of Object.entries(cut)) out[key] = Math.max(out[key], value + ROOM[key] * 0.62);
  return out;
};

const product = (lists) => lists.reduce((all, list) => all.flatMap((one) => list.map((item) => [...one, item])), [[]]);

/** The two segments that tie a loupe to the outline of its spot, corner to corner, round neither's inside. */
export function loupeLinks(spot, frame) {
  const cornersOf = (box) => [[box.x, box.y], [box.x + box.w, box.y], [box.x + box.w, box.y + box.h], [box.x, box.y + box.h]];
  const [a, b] = [cornersOf(spot), cornersOf(frame)];
  const inner = (box) => grown(box, -1);
  return a.map((from, i) => [from, b[i]])
    .filter(([from, to]) => !through(from, to, inner(spot)) && !through(from, to, inner(frame)))
    .slice(0, 2);
}

/** How large a loupe is, for its places and how many loupes there are. */
function loupeSize(group, count) {
  if (group.length > 10) return count > 1 ? { w: 560, h: 400 } : { w: 780, h: 540 };
  if (group.length > 5) return count > 1 ? { w: 500, h: 350 } : { w: 600, h: 420 };
  return count > 1 ? { w: 440, h: 310 } : { w: 540, h: 370 };
}

/** The view inside a loupe: its places framed with room for their labels. */
function loupeView(group, size, depth) {
  const room = group.length > 5 ? { left: 110, right: 110, top: 70, bottom: 80 } : { left: 120, right: 120, top: 72, bottom: 84 };
  return fitView(group, { width: size.w, height: size.h }, room, closest(depth));
}

/** The box, on the main view, of the ground a loupe shows. */
function spotOf(view, loupe, frame = PAGE) {
  const [x, y] = project(view, frame, [loupe.view.lon, loupe.view.lat]);
  const per = 2 ** (view.zoom - loupe.view.zoom);
  const w = Math.max(LEAST_SPOT, loupe.size.w * per);
  const h = Math.max(LEAST_SPOT * 0.75, loupe.size.h * per);
  return { x: x - w / 2, y: y - h / 2, w, h };
}

/** The places whose dots a loupe's ground holds whole, its own and any other near them. */
const inLoupe = ({ size, view }, places) => places.filter((place) => {
  const [x, y] = project(view, { width: size.w, height: size.h }, [place.lon, place.lat]);
  return x > DOT && y > DOT && x < size.w - DOT && y < size.h - DOT;
});

/** A loupe for `group`, and for whatever else its ground would show beside it. */
function loupeOf(group, groups, places, count, depth) {
  const size = loupeSize(group, count);
  const loupe = { group, size, view: loupeView(group, size, depth(group)) };
  const more = inLoupe(loupe, places).filter((one) => !group.includes(one));
  if (!more.length) return loupe;
  const whole = groups.filter((one) => one === group || one.some((place) => group.includes(place) || more.includes(place))).flat();
  return loupeOf(whole.sort((a, b) => a.number - b.number), groups, places, count, depth);
}

/** The groups worth a loupe on this view, two at most, each with its size and its own view. */
function loupesFor(places, view, depth) {
  const groups = together(places, view);
  const worth = (loupe) => loupe.view.zoom - view.zoom >= WORTH;
  const build = (count) => groups.filter((group) => group.length > 1).map((group) => {
    const wide = loupeOf(group, groups, places, count, depth);
    if (worth(wide)) return wide;
    // a string of places with no end: the group alone, its neighbours shown in it as on the map
    const size = loupeSize(group, count);
    return { group, size, view: loupeView(group, size, depth(group)) };
  }).filter(worth)
    .sort((a, b) => b.group.length - a.group.length || spreadOf(a.group) - spreadOf(b.group) || a.group[0].number - b.group[0].number)
    .filter((one, i, all) => !all.slice(0, i).some((other) => other.group.some((place) => one.group.includes(place))));
  const found = build(1);
  return found.length < 2 ? found : build(2).slice(0, MOST_LOUPES);
}

/** Towns a map names, and how near another a town's name may stand. */
const MOST_TOWNS = 5;
const TOWN_DOT = 9;

/** The towns to name on a view: the largest first, apart from one another and from the places. */
function townsOn(view, towns, { taken, measure }) {
  const out = [];
  const inside = { x: 30, y: 30, w: PAGE.width - 60, h: PAGE.height - 60 };
  for (const town of towns) {
    if (out.length >= MOST_TOWNS) break;
    const [x, y] = at(view, town);
    if (x < inside.x || y < inside.y || x > inside.x + inside.w || y > inside.y + inside.h) continue;
    if (out.some((one) => Math.hypot(one.x - x, one.y - y) < 190)) continue;
    const dot = dotBox([x, y], TOWN_DOT + 6);
    if (taken.some((box) => overlaps(box, dot, 4))) continue;
    const w = measure(town.name, TYPE.town);
    const h = 28;
    const box = [
      { x: x + 13, y: y - h / 2, align: 'left' }, { x: x - 13 - w, y: y - h / 2, align: 'left' },
      { x: x - w / 2, y: y - 12 - h, align: 'left' }, { x: x - w / 2, y: y + 12, align: 'left' },
    ].map((one) => ({ ...one, w, h })).find((one) => one.x > 16 && one.x + w < PAGE.width - 16 && one.y > 14 && one.y + h < PAGE.height - 14
      && !taken.some((other) => overlaps(one, other, 6)) && !out.some((other) => overlaps(one, other.box, 10)));
    if (box) out.push({ x, y, name: town.name, box, dot });
  }
  return out;
}

/** The farthest town worth pointing at, in metres: the nearest of all, then the next. */
const FARTHEST = Object.freeze({ nearest: 150_000, next: 75_000 });

/** A distance as a pointer says it, `42 km`, to five past fifty. */
export function roundKm(metres) {
  const km = metres / 1000;
  if (km < 10) return `${Math.max(1, Math.round(km))} km`;
  if (km < 50) return `${Math.round(km)} km`;
  return `${Math.round(km / 5) * 5} km`;
}

/** How far round a pointer may stand from the way its town lies, in radians: it still points there. */
const ASIDE = 0.55;
const WHOLE = Object.freeze({ x: 0, y: 0, w: PAGE.width, h: PAGE.height });
/** The room an arrow takes beside its town's name. */
export const POINTER = 38;

/** A box all along the edges of some ground, a step at a time. */
function alongEdges({ w, h }, ground, margin) {
  const [x0, x1, y0, y1] = [ground.x + margin, ground.x + ground.w - margin - w, ground.y + margin, ground.y + ground.h - margin - h];
  const out = [];
  for (let x = x0; x <= x1; x += 20) out.push({ x, y: y0, w, h }, { x, y: y1, w, h });
  for (let y = y0; y <= y1; y += 20) out.push({ x: x0, y, w, h }, { x: x1, y, w, h });
  return out;
}

/**
 * The way to the nearest towns when the map names none: an arrow at the edge the town
 * lies past, its name and how far it is from the places. The nearest, then the next when
 * it lies another way: a town is never said past a nearer one that is not, on the page
 * under a label or a picture, the same way, or with no room, as it would pass for the nearest.
 * They stand along the page's edges, or along those of `ground`, what the pictures leave of it.
 */
function pointersOn(view, places, towns, { taken, measure, ground = null }) {
  const [cx, cy] = [PAGE.width / 2, PAGE.height / 2];
  const spot = middleOf(places);
  const out = [];
  const near = towns.map((town) => ({ town, away: distance(spot, [town.lon, town.lat]) })).sort((a, b) => a.away - b.away).slice(0, 2);
  for (const { town, away } of near) {
    const [x, y] = at(view, town);
    const onPage = x > 0 && y > 0 && x < PAGE.width && y < PAGE.height;
    if (onPage || away > (out.length ? FARTHEST.next : FARTHEST.nearest)) break;
    const angle = Math.atan2(y - cy, x - cx);
    if (out.some((one) => Math.cos(one.angle - angle) > 0.5)) break;
    const label = `${town.name} ${roundKm(away)}`;
    const size = { w: measure(label, TYPE.town) + POINTER, h: 30 };
    let box = null;
    let least = ASIDE;
    for (const one of [...alongEdges(size, WHOLE, 20), ...(ground ? alongEdges(size, ground, 27) : [])]) {
      const [mx, my] = middle(one);
      const off = Math.abs(((Math.atan2(my - cy, mx - cx) - angle + Math.PI * 3) % (Math.PI * 2)) - Math.PI);
      // well clear of a label, or the town would read as its name
      if (off < least && !taken.some((other) => overlaps(one, other, 26))) [box, least] = [one, off];
    }
    if (!box) break;
    out.push({ box, label, angle });
  }
  return out;
}

/** The locator in `box`: its region, the spot, and the ground the map shows when that is large enough to outline. */
function locatorIn(box, { world, places, view }) {
  const region = locatorRegion(world, places, { aspect: box.w / box.h });
  const spot = locate(region, box, region.spot);
  const cornersOf = [[0, 0], [PAGE.width, 0], [PAGE.width, PAGE.height], [0, PAGE.height]].map(([x, y]) => {
    const [cx, cy] = toWorld([view.lon, view.lat], view.zoom);
    const [lon, lat] = fromWorld([cx + x - PAGE.width / 2, cy + y - PAGE.height / 2], view.zoom);
    return locate(region, box, [wrapped(lon), lat]);
  });
  const width = Math.abs(cornersOf[1][0] - cornersOf[0][0]);
  return { box, region, spot, outline: width > 22 && width < box.w * 1.4 ? cornersOf : null, names: region.names.slice(0, 2) };
}

/** What two labels and a line may not stand on, of a plan's insets. */
const insetBoxes = (plan) => [...plan.loupes.map((one) => one.box), ...(plan.locator ? [plan.locator.box] : [])];

/** Where the scale stands, and its box on the page. */
function mainScale(view, { scaleRight = false, creditTop = 0 }) {
  const scale = scaleIn(view, { x: 0, y: 0, w: PAGE.width, h: PAGE.height }, { right: scaleRight, lift: scaleRight ? creditTop : 0 });
  return { scale, box: scaleBox(scale) };
}

/** The widest a scale bar and its words come, for what is laid out before the view is known. */
const scaleRoom = ({ scaleRight = false, creditTop = 0 }) => scaleBox({
  x: scaleRight ? PAGE.width - MARGIN - 170 : MARGIN, y: PAGE.height - MARGIN - (scaleRight ? creditTop : 0), length: 170,
});

/**
 * The map alone. `places`: `{ number, time, lon, lat, country? }`. The rest:
 *
 * - `measure(text, font)`: how wide words are drawn.
 * - `furniture`: the boxes of what signs and credits the map, `scaleRight` and `creditTop`
 *   where the scale stands beside them.
 * - `world`: Natural Earth's countries, or null for no locator. `towns`: the largest first.
 * - `depth(places)`: the deepest tile zoom the ground has pixels at over some places.
 * - `line`: the places joined in the video's order.
 */
export function mapPlan(all, {
  measure, furniture = [], scaleRight = false, creditTop = 0, world = null, towns = [], depth = () => MAX_TILE_ZOOM, line = false,
}) {
  const crowded = all.length > CROWD;
  const places = crowded ? all.map((one) => ({ ...one, time: '' })) : all;
  const held = [...furniture, scaleRoom({ scaleRight, creditTop })];
  const deepest = closest(depth(places));
  const base = fitView(places, PAGE, ROOM, deepest);
  const loupes = loupesFor(places, base, depth);
  const locatorSlots = world ? slots(LOCATOR.w, LOCATOR.h, held) : [];
  const corner = ({ across, down }) => (across === 'centre' || down === 'centre' ? 60 : 0) + (down === 'top' ? 0 : 14) + (across === 'left' ? 0 : 10);

  const standing = (view) => places.map((one) => at(view, one));
  // a place's own room: its dot, and enough beside it for a label to start
  const costOf = (view, spots, insets) => {
    let cost = (base.zoom - view.zoom) * 900;
    const dots = spots.map((spot) => grown(dotBox(spot), 16));
    for (const inset of insets) {
      for (const dot of dots) if (overlaps(dot, inset)) cost += 2e4 + shared(dot, inset);
    }
    for (const dot of dots) for (const box of held) if (overlaps(dot, box)) cost += 6e3;
    return cost;
  };

  /** What the loupes cost where they stand: far from their spot, over it, or their links over a place, `placed`. */
  const loupeCost = (view, placed, laid) => {
    const dots = placed.map((spot) => dotBox(spot));
    const spots = laid.map((one) => spotOf(view, one));
    const links = laid.map((one, i) => loupeLinks(spots[i], one.box));
    let cost = 0;
    laid.forEach((one, i) => {
      const [a, b] = [middle(spots[i]), middle(one.box)];
      cost += Math.hypot(a[0] - b[0], a[1] - b[1]) * 0.22;
      for (const other of laid) if (overlaps(spots[i], other.box, 44)) cost += 2e4;
      for (const [from, to] of links[i]) {
        dots.forEach((dot, index) => { if (through(from, to, dot) && !one.group.includes(places[index])) cost += 700; });
        if (links.some((other, j) => j !== i && other.some(([c, d]) => crosses(from, to, c, d)))) cost += 700;
      }
    });
    return { cost, spots, links };
  };

  // the loupes first, then the locator in what they leave
  let best = [{ cost: 0, view: base, loupes: [], room: ROOM }];
  if (loupes.length) {
    const lists = loupes.map((one) => slots(one.size.w, one.size.h, held).flatMap((slot) => cuts(slot).map((cut) => ({ slot, cut }))));
    best = [];
    for (const pick of product(lists)) {
      const boxes = pick.map((one) => one.slot.box);
      if (boxes.length > 1 && overlaps(boxes[0], boxes[1], 14)) continue;
      const room = roomWith(ROOM, ...pick.map((one) => one.cut));
      if (PAGE.width - room.left - room.right < 260 || PAGE.height - room.top - room.bottom < 170) continue;
      const view = fitView(places, PAGE, room, deepest);
      const spots = standing(view);
      const laid = loupes.map((one, i) => ({ ...one, box: boxes[i] }));
      const cost = costOf(view, spots, boxes) + loupeCost(view, spots, laid).cost;
      best.push({ cost, view, room, loupes: laid });
    }
    best = best.sort((a, b) => a.cost - b.cost).slice(0, 8);
    if (!best.length) best = [{ cost: 0, view: base, loupes: [], room: ROOM }];
  }
  if (locatorSlots.length) {
    const located = best.flatMap((plan) => locatorSlots.flatMap((slot) => cuts(slot).map((cut) => {
      const boxes = plan.loupes.map((one) => one.box);
      if (boxes.some((box) => overlaps(slot.box, box, 14))) return null;
      const room = roomWith(plan.room, cut);
      if (PAGE.width - room.left - room.right < 260 || PAGE.height - room.top - room.bottom < 170) return null;
      const view = fitView(places, PAGE, room, deepest);
      const spots = standing(view);
      const tied = loupeCost(view, spots, plan.loupes);
      let cost = costOf(view, spots, [...boxes, slot.box]) + corner(slot) + tied.cost;
      tied.spots.forEach((spot) => { if (overlaps(spot, slot.box, 20)) cost += 2e4; });
      for (const [from, to] of tied.links.flat()) if (through(from, to, slot.box)) cost += 3e3;
      return { ...plan, cost, view, room, locatorBox: slot.box };
    })).filter(Boolean)).sort((a, b) => a.cost - b.cost).slice(0, 6);
    // the loupes may leave it no corner: the map goes without
    if (located.length) best = located;
  }

  // the cheapest once its labels are laid out: they only add to what an arrangement costs
  let plan = null;
  for (const one of crowded ? best.slice(0, 1) : best) {
    if (plan && one.cost >= plan.cost) break;
    const whole = finish(one, { places, measure, furniture, scaleRight, creditTop, line });
    if (!plan || whole.cost < plan.cost) plan = whole;
  }
  const taken = [...furniture, plan.scaleBox, ...insetBoxes({ ...plan, locator: plan.locatorBox ? { box: plan.locatorBox } : null }),
    ...plan.labels.map((one) => one.box), ...plan.dots.map((one) => one.box), ...plan.loupes.flatMap((one) => [one.spot, ...one.links.flatMap(beads)])];
  const named = townsOn(plan.view, towns, { taken, measure });
  return {
    ...plan,
    kind: 'map',
    pictures: [],
    towns: named,
    pointers: named.length ? [] : pointersOn(plan.view, places, towns, { taken, measure }),
    locator: plan.locatorBox ? locatorIn(plan.locatorBox, { world, places, view: plan.view }) : null,
  };
}

/** An arrangement's dots and labels laid out on its view, and what it costs in all. */
function finish(plan, { places, measure, furniture, scaleRight, creditTop, line }) {
  const { view } = plan;
  const { scale, box: barBox } = mainScale(view, { scaleRight, creditTop });
  const grouped = new Set(plan.loupes.flatMap((one) => one.group));
  const loupes = plan.loupes.map((one) => {
    const spot = spotOf(view, one);
    return { ...one, spot, links: loupeLinks(spot, one.box), ...insideLoupe(one, places, measure, line) };
  });
  const dots = places.map((place) => {
    const [x, y] = at(view, place);
    return { x, y, number: place.number, box: dotBox([x, y]), small: grouped.has(place) };
  });
  const items = [];
  const marks = [];
  places.forEach((place, i) => {
    if (grouped.has(place)) return;
    const size = labelSize(measure, place.number, place.time);
    items.push({ id: `place-${place.number}`, anchor: dots[i].box, ...size, number: String(place.number), time: place.time ?? '' });
    marks.push({ id: `place-${place.number}`, box: dots[i].box });
  });
  loupes.forEach((one) => {
    const id = `group-${one.group[0].number}`;
    const words = groupWords(one.group);
    items.push({ id, anchor: one.spot, ...labelSize(measure, words), number: words, time: '' });
    marks.push({ id, box: one.spot });
  });
  const inOrder = [...places].sort((a, b) => a.number - b.number).map((place) => at(view, place));
  const placed = layLabels(items, {
    bounds: { x: 14, y: 14, w: PAGE.width - 28, h: PAGE.height - 28 },
    dots: marks,
    taken: [...furniture, barBox, ...loupes.map((one) => one.box), ...(plan.locatorBox ? [plan.locatorBox] : [])],
    lines: [...segments(line ? inOrder : null), ...loupes.flatMap((one) => one.links)],
  });
  return {
    ...plan, cost: plan.cost + placed.cost, loupes, dots, scale, scaleBox: barBox, clear: placed.clear,
    line: line ? inOrder : null,
    labels: placed.labels,
  };
}

/** A path as its segments, none for no path. */
const segments = (path) => (path ?? []).slice(1).map((to, i) => [path[i], to]);

/** What labels with no time cost beside labels with theirs: anything but covering something is better. */
const TIMELESS = 2e5;

/**
 * The labels of `items` laid out (`labels.placeLabels`), each with what it says: with
 * their times, or their numbers alone where so many stand together that times leave no
 * room. `#scenes`, in the post, says every time.
 */
export function layLabels(items, where) {
  const lay = (list) => {
    const { labels, clear, cost } = placeLabels(list, where);
    return { clear, cost, labels: labels.map((one, i) => ({ ...one, number: list[i].number, time: list[i].time, slip: list[i].slip })).filter((one) => one.box) };
  };
  const full = lay(items);
  if (full.clear || !items.some((one) => one.time)) return full;
  const bare = lay(items.map((one) => ({ ...one, w: one.slip, time: '' })));
  return bare.cost + TIMELESS < full.cost ? { ...bare, cost: bare.cost + TIMELESS } : full;
}

/** A loupe's own dots, labels and scale, in the page's pixels. */
function insideLoupe({ group, size, view, box }, places, measure, joined) {
  const frame = { width: size.w, height: size.h };
  const spot = (place) => {
    const [x, y] = project(view, frame, [place.lon, place.lat]);
    return [box.x + x, box.y + y];
  };
  const shown = places.filter((one) => group.includes(one) || inLoupe({ size, view }, [one]).length);
  const dots = shown.map((place) => {
    const [x, y] = spot(place);
    return { x, y, number: place.number, box: dotBox([x, y]) };
  });
  const scale = scaleIn(view, box, { most: 110, margin: 14 });
  const items = shown.map((place, i) => ({
    id: `place-${place.number}`, anchor: dots[i].box, ...labelSize(measure, place.number, place.time), number: String(place.number), time: place.time ?? '',
  }));
  const line = joined ? [...places].sort((a, b) => a.number - b.number).map(spot) : null;
  const placed = layLabels(items, {
    bounds: grown(box, -9),
    dots: dots.map((one) => ({ id: `place-${one.number}`, box: one.box })),
    taken: [scaleBox(scale, 24)],
    lines: segments(line),
  });
  return { dots, labels: placed.labels, scale, clear: placed.clear, line };
}

export { at, dotBox, locatorIn, mainScale, scaleRoom, townsOn, pointersOn };
