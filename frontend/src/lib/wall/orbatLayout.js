/**
 * Where every unit of an order of battle is drawn: a day's tree and its folds in, boxes and
 * lines out, and nothing else read or written.
 *
 * Forces stand side by side, each in its own zone, the small ones stacked in one column. Inside
 * a force the big units go in a row, wrapped when it is long; under each of them the others are
 * listed one below the other, each indented under its command, and a long list takes several
 * columns rather than one endless line. No two cards ever overlap. A note stands under the card it
 * is about or at the head of its force, and one about nobody in a row under them all.
 *
 * A day changes what it changes and nothing beside: a zone, and in it what stands under each
 * command, keeps the room it takes on its fullest day (`reserveOf`).
 */
import { sizeOf as cardSize } from './peopleCards.js';

/** A card's width and heights, and the air about it, in world units. */
export const CARD = Object.freeze({ w: 272, least: 150, big: 92, small: 56, tiny: 46, site: 17 });
const GAP = Object.freeze({ x: 16, y: 8, row: 36, list: 10, inset: 18, zone: 24 });
/** A zone: the air in it, its head, and the button at its foot with the air over it. */
const ZONE = Object.freeze({ pad: 16, head: 64, foot: 34, over: 10 });
/** Where the next force would stand, and a note about nobody. */
const SPARE = Object.freeze({ w: 200, h: 62 });
const NOTE = 220;
/** A list this many cards long is not cut. */
const LIST = 8;
/** As many big units as stand in one row before it wraps. */
const ROW = 6;
/** How much wider than tall a wall is drawn, as a screen is. */
const WIDE = 1.9;
/** Units of this rank stand in a row of their own under their command: a brigade and above. */
const LOFTY = 5;
const REGIMENT = 4;

/** The zone of the units that stand under nothing shown. */
export const LOOSE = 'loose';

const sum = (list, of) => list.reduce((total, item) => total + of(item), 0);

/** The height of a note's words at a width. */
const noteHeight = (note, w) => cardSize({ kind: 'note', text: note.text, w }).h;
/** The notes by who they are about: `Map(id → notes)`, null for those about nobody. */
function notesBy(notes) {
  const out = new Map();
  for (const note of notes) out.set(note.on ?? null, [...(out.get(note.on ?? null) ?? []), note]);
  return out;
}

/**
 * The one drawing: `{ cards: Map(id → { id, x, y, w, h, big, parent, force }), zones: [{ id, x, y,
 * w, h, loose, foot }], notes: [{ id, on, x, y, w, h }], edges: [{ id, from, to, points }], spare,
 * box }`, `foot` how far down a zone the next unit would stand, `spare` where the next force would.
 *
 *   forest    `forcesAt` of the day
 *   tree      `readTree`, for what a command ever had
 *   folded    the folded units (`lib/wall/orbatFold.js`)
 *   sites     the units whose card has a line for where it is, or null for none
 *   notes     `[{ id, text, on }]`, `on` the unit or the force one is about, null for nobody
 *   reserve   `reserveOf`'s room, or null to draw the day at its own size
 */
export function layoutOrbat({ forest, tree, folded = new Set(), sites = null, notes = [], reserve = null }) {
  const about = notesBy(notes);
  const draw = drawing(tree, folded, sites, about, reserve?.under);
  /** The notes at the head of a force, side by side in as many rows as its width asks. */
  const headed = (id, w) => shelve(about.get(id) ?? [], w - 2 * ZONE.pad, CARD.w, 10);
  const plots = plotsOf(forest).map((plot) => {
    const body = draw.arrange(plot.units, plot.force);
    const own = sizeOf(body);
    const kept = reserve?.zones.get(plot.id);
    return { ...plot, body, w: Math.max(own.w, kept?.w ?? 0), h: Math.max(own.h, kept?.h ?? 0) };
  });
  const zones = [];
  const { places, spare } = settle(plots, reserve?.zones, (id, w) => headed(id, w).h);
  for (const [plot, place] of places) {
    const head = headed(plot.id, place.w);
    head.put(place.x + ZONE.pad, place.y + ZONE.head, (note) => draw.notes.push(note));
    const top = ZONE.head + head.h;
    zones.push({ id: plot.id, ...place, loose: !plot.force, foot: top + (plot.body ? plot.body.h + ZONE.over : 0) });
    if (plot.body) plot.body.put(place.x + (place.w - plot.body.w) / 2, place.y + top, null);
  }
  const drawn = boxOf(zones);
  shelve(about.get(null) ?? [], Math.max(drawn?.w ?? 0, 3 * NOTE), NOTE, GAP.x).put(0, drawn ? Math.max(drawn.h, spare.y + spare.h) + GAP.zone : 0, (note) => draw.notes.push(note));
  return { cards: draw.cards, zones, notes: draw.notes, edges: draw.edges, spare, box: boxOf([...zones, ...draw.notes]) };
}

/** Notes side by side over a width, the next row under the tallest: `{ h, put(x, y, give) }`, `h` with the air under them. */
function shelve(notes, room, w, air) {
  const columns = Math.max(1, Math.floor((room + GAP.x) / (w + GAP.x)));
  const rows = [];
  for (let i = 0; i < notes.length; i += columns) {
    const row = notes.slice(i, i + columns).map((note) => ({ id: note.id, on: note.on ?? null, w, h: noteHeight(note, w) }));
    rows.push({ row, h: Math.max(...row.map((note) => note.h)) + air });
  }
  return {
    h: sum(rows, (each) => each.h),
    put(x, y, give) {
      for (const { row, h } of rows) {
        row.forEach((note, i) => give({ ...note, x: x + i * (w + GAP.x), y }));
        y += h;
      }
    },
  };
}

/**
 * The most room everything takes over some days: `{ zones: Map(zone → { w, h }), under: Map(command
 * → { rows, columns, w, h }) }`, the zones in the wall's own order. What stands under a command
 * widens what it stands under in turn, so the days are measured until nothing grows.
 */
export function reserveOf({ forests, tree, roots, folded, sites = null, notes = [] }) {
  const about = notesBy(notes);
  const zones = new Map();
  const under = new Map();
  let grew = true;
  const most = (map, id, size) => {
    const kept = map.get(id) ?? {};
    const next = Object.fromEntries(Object.entries(size).map(([key, value]) => [key, Math.max(value, kept[key] ?? 0)]));
    if (Object.keys(next).some((key) => next[key] !== kept[key])) grew = true;
    map.set(id, { ...kept, ...next });
  };
  for (let pass = 0; grew && pass < 8; pass++) {
    grew = false;
    for (const forest of forests) {
      const draw = drawing(tree, folded, sites, about, under, (id, size) => most(under, id, size));
      for (const plot of plotsOf(forest)) most(zones, plot.id, sizeOf(draw.arrange(plot.units, plot.force)));
    }
  }
  return { zones: new Map([...roots, LOOSE].filter((id) => zones.has(id)).map((id) => [id, zones.get(id)])), under };
}

/** The zones a day has, in the order the wall names them, what stands under nothing last. */
function plotsOf(forest) {
  const plots = forest.forces.map((force) => ({ id: force.id, force, units: force.units }));
  if (forest.loose.length) plots.push({ id: LOOSE, force: null, units: forest.loose });
  return plots;
}

const sizeOf = (body) => ({
  w: Math.max(CARD.w, body?.w ?? 0) + 2 * ZONE.pad,
  h: ZONE.head + (body ? body.h + ZONE.over : 0) + ZONE.foot + ZONE.pad,
});

function boxOf(all) {
  if (!all.length) return null;
  const right = Math.max(...all.map((each) => each.x + each.w));
  const bottom = Math.max(...all.map((each) => each.y + each.h));
  return { x: 0, y: 0, w: right, h: bottom };
}

/**
 * Side by side in lines as wide as a screen is, the small ones stacked where the first stood:
 * `{ places: [[plot, box]], spare }`. `more(id, w)` is what the notes of a force add to its height.
 */
function settle(plots, reserve, more) {
  // a force that is elsewhere today keeps its place for the day it comes back
  const missing = [...(reserve ?? [])].filter(([id]) => !plots.some((plot) => plot.id === id)).map(([id, size]) => ({ id, ...size, missing: true }));
  const all = [...plots, ...missing].map((plot) => ({ ...plot, h: plot.h + more(plot.id, plot.w) }));
  if (reserve) {
    const order = new Map([...reserve.keys()].map((id, i) => [id, i]));
    all.sort((a, b) => (order.get(a.id) ?? 1e6) - (order.get(b.id) ?? 1e6));
  }
  const narrow = CARD.w + 2 * ZONE.pad;
  const tallest = Math.max(560, ...all.filter((plot) => plot.w > narrow).map((plot) => plot.h));
  const towers = [];
  let open = null;
  for (const plot of all) {
    if (plot.w > narrow) {
      towers.push({ w: plot.w, h: plot.h, plots: [plot] });
    } else if (open && open.h + GAP.zone + plot.h <= tallest) {
      open.h += GAP.zone + plot.h;
      open.plots.push(plot);
    } else {
      open = { w: plot.w, h: plot.h, plots: [plot], small: true };
      towers.push(open);
    }
  }
  const reach = Math.max(...towers.map((tower) => tower.w), Math.sqrt(sum(towers, (tower) => (tower.w + GAP.zone) * (tower.h + GAP.zone)) * WIDE), 0);
  const out = [];
  let [x, y, tall] = [0, 0, 0];
  let line = [];
  const close = () => {
    for (const place of line) place.h = tall;
    y += tall + GAP.zone;
    [x, tall, line] = [0, 0, []];
  };
  // two forces facing each other stay side by side: a line is only cut once it is well too long
  const cut = Math.max(reach * 1.25, 2 * 1600);
  for (const tower of towers) {
    if (x && x + tower.w > cut) close();
    let top = y;
    for (const plot of tower.plots) {
      const place = { x, y: top, w: plot.w, h: plot.h };
      top += plot.h + GAP.zone;
      if (!tower.small) line.push(place);
      if (!plot.missing) out.push([plot, place]);
    }
    x += tower.w + GAP.zone;
    tall = Math.max(tall, tower.h);
  }
  if (x + SPARE.w > cut) close();
  const spare = { x, y, ...SPARE };
  close();
  return { places: out, spare };
}

/**
 * Everything one drawing needs: measured first, put in place after. `kept` is what stands under
 * each command at its largest, and `note(command, size)` hears how large it is this time.
 */
function drawing(tree, folded, sites, about = new Map(), kept = null, note = () => {}) {
  const cards = new Map();
  const edges = [];
  const notes = [];
  const everHad = (id) => tree.under.has(id);
  const peak = (id) => tree.peak.get(id) ?? 0;

  const heightOf = (node, big) =>
    (big ? CARD.big : node.rank !== null && node.rank <= 2 ? CARD.tiny : CARD.small) + (sites && (big || sites.has(node.id)) ? CARD.site : 0);
  /** Whether a unit stands in the row under its command rather than in the list. */
  const standsOut = (node, force) =>
    (node.rank ?? 0) >= LOFTY || ((node.rank === null || node.rank === REGIMENT) && everHad(node.id)) || (force && peak(force.id) <= ROW);
  const shown = (node) => (folded.has(node.id) ? [] : node.units);

  const card = (node, box) => cards.set(node.id, { id: node.id, parent: node.parent, force: node.force, ...box });
  const edge = (from, node, points) => from && edges.push({ id: node.id, from: from.id, to: node.id, points });

  // -- what is written about a unit, under its card and clear of the line to what it commands

  const words = (id, w) => sum(about.get(id) ?? [], (each) => GAP.y + noteHeight(each, w - GAP.inset));
  function putWords(id, x, y, w) {
    for (const each of about.get(id) ?? []) {
      const h = noteHeight(each, w - GAP.inset);
      notes.push({ id: each.id, on: id, x, y: y + GAP.y, w: w - GAP.inset, h });
      y += GAP.y + h;
    }
  }

  // -- a list: one unit below the other, each command's own indented under it

  /** How wide what stands under a card of a list is. */
  const inner = (w) => (w - GAP.inset < CARD.least ? w : w - GAP.inset);
  const listHeight = (units, w) => sum(units, (node) => rowHeight(node, w) + GAP.y) - (units.length ? GAP.y : 0);
  function rowHeight(node, w) {
    const under = shown(node);
    return heightOf(node, false) + words(node.id, w) + (under.length ? GAP.y + listHeight(under, inner(w)) : 0);
  }
  /** `reach(node, y)` draws the line to a card of this list, its middle at `y`. */
  function putList(units, x, y, w, reach) {
    for (const node of units) {
      const h = heightOf(node, false);
      card(node, { x, y, w, h, big: false });
      reach(node, x, y + h / 2);
      putWords(node.id, x + GAP.inset, y + h, w);
      const under = shown(node);
      if (under.length) {
        const bottom = y + h;
        putList(under, x + w - inner(w), bottom + words(node.id, w) + GAP.y, inner(w), (kid, kidX, kidY) => edge(node, kid, [[x + 9, bottom], [x + 9, kidY], [kidX, kidY]]));
      }
      y += rowHeight(node, w) + GAP.y;
    }
  }

  const rowsOf = (units) => sum(units, (node) => 1 + rowsOf(shown(node)));
  /** A list in as many columns as it needs, each a rail of its own: `{ w, h, put }`. */
  function listBlock(parent, units, inset) {
    // cut the same on every day, whatever a day takes out of it
    const own = rowsOf(units);
    const rows = Math.max(own, (parent && kept?.get(parent.id)?.rows) || 0);
    const tall = rows <= LIST ? Infinity : Math.max(LIST, Math.ceil(Math.sqrt(rows) * 1.35));
    const cut = tall === Infinity ? Infinity : tall * (CARD.small + GAP.y);
    const columns = [];
    let column = null;
    for (const node of units) {
      const h = rowHeight(node, CARD.w - inset);
      if (!column || (column.h + h > cut && column.units.length)) {
        column = { units: [], h: 0 };
        columns.push(column);
      }
      column.units.push(node);
      column.h += h + GAP.y;
    }
    const wide = Math.max(columns.length, (parent && kept?.get(parent.id)?.columns) || 0);
    if (parent) note(parent.id, { rows: own, columns: wide });
    return {
      columns: wide,
      w: wide * CARD.w + (wide - 1) * GAP.x,
      h: Math.max(0, ...columns.map(({ h }) => h - GAP.y)),
      put(x, y, trunk) {
        columns.forEach(({ units: listed }, i) => {
          const left = x + i * (CARD.w + GAP.x);
          putList(listed, left + inset, y, CARD.w - inset, (node, cardX, middle) => trunk?.(node, [[left + 9, middle], [cardX, middle]]));
        });
      },
    };
  }

  // -- a row: the big units side by side, each with its own under it

  function block(node) {
    const h = heightOf(node, true);
    const said = words(node.id, CARD.w);
    const body = arrange(shown(node), node);
    if (body) note(node.id, { w: body.w, h: body.h });
    const room = folded.has(node.id) ? null : kept?.get(node.id);
    const w = Math.max(CARD.w, body?.w ?? 0, room?.w ?? 0);
    const list = body?.list;
    const deep = Math.max(body?.h ?? 0, room?.h ?? 0);
    return {
      w,
      h: h + said + (deep ? (list ? GAP.list : GAP.row) + deep : 0),
      put(x, y, trunk) {
        const at = { x: x + (list ? 0 : (w - CARD.w) / 2), y, w: CARD.w, h };
        card(node, { ...at, big: true });
        trunk?.(node, [[at.x + at.w / 2, y]]);
        putWords(node.id, at.x + (list ? GAP.inset : GAP.inset / 2), y + h, CARD.w);
        body?.put(x + (list ? 0 : (w - body.w) / 2), y + h + said + (list ? GAP.list : GAP.row), { ...at, id: node.id });
      },
    };
  }

  /**
   * What stands under a unit, or in a force (its `depth` 0, with no card to draw lines from):
   * `{ w, h, list, put(x, y, from) }`, or null when nothing does.
   */
  function arrange(units, parent) {
    if (!units.length) return null;
    const force = parent?.depth === 0 ? parent : null;
    const apart = !parent;
    const big = apart ? [] : units.filter((node) => standsOut(node, force));
    const rest = big.length ? units.filter((node) => !big.includes(node)) : units;
    const inset = apart || (force && !big.length) ? 0 : GAP.inset;
    const listed = rest.length ? listBlock(parent, rest, inset) : null;
    if (!big.length && listed.columns === 1) {
      return {
        w: listed.w, h: listed.h, list: true,
        put: (x, y, from) => listed.put(x, y, from && ((node, end) => edge(from, node, [[from.x + 9, from.y + from.h], ...end]))),
      };
    }

    const blocks = [...big.map(block), ...(listed ? [listed] : [])];
    const most = Math.max(blocks.length, parent ? peak(parent.id) : 0);
    const reach = Math.max(...blocks.map(({ w }) => w), ROW * (CARD.w + GAP.x), Math.sqrt(most * (CARD.w + GAP.x) * 720));
    const lines = [];
    let line = null;
    for (const item of blocks) {
      if (!line || line.w + GAP.x + item.w > reach) {
        line = { items: [], w: -GAP.x, h: 0 };
        lines.push(line);
      }
      line.items.push(item);
      line.w += GAP.x + item.w;
      line.h = Math.max(line.h, item.h);
    }
    const gutter = lines.length > 1 && !force ? GAP.x : 0;
    const w = Math.max(...lines.map((each) => each.w)) + gutter;
    return {
      w,
      h: sum(lines, (each) => each.h) + (lines.length - 1) * GAP.row,
      put(x, y, from) {
        let top = y;
        lines.forEach((each, i) => {
          let left = x + gutter + (lines.length > 1 ? 0 : (w - gutter - each.w) / 2);
          const start = from && [[from.x + from.w / 2, from.y + from.h], [from.x + from.w / 2, y - GAP.row / 2]];
          const bus = top - GAP.row / 2;
          const down = start && (i ? [...start, [x + 5, y - GAP.row / 2], [x + 5, bus]] : start);
          for (const item of each.items) {
            item.put(left, top, down && ((node, end) => edge(from, node, [...down, [end[0][0], bus], ...end])));
            left += item.w + GAP.x;
          }
          top += each.h + GAP.row;
        });
      },
    };
  }

  return { cards, notes, edges, arrange };
}

/** A line through right angles as an SVG path, its corners rounded. */
export function pathOf(points, radius = 8) {
  const way = points.filter((point, i) => !i || Math.abs(point[0] - points[i - 1][0]) + Math.abs(point[1] - points[i - 1][1]) > 0.5);
  if (way.length < 2) return '';
  const n = (value) => Math.round(value * 10) / 10;
  let path = `M${n(way[0][0])} ${n(way[0][1])}`;
  for (let i = 1; i < way.length - 1; i++) {
    const [before, at, after] = [way[i - 1], way[i], way[i + 1]];
    const toward = (to) => {
      const far = Math.hypot(to[0] - at[0], to[1] - at[1]);
      const r = Math.min(radius, far / 2);
      return [at[0] + ((to[0] - at[0]) / far) * r, at[1] + ((to[1] - at[1]) / far) * r];
    };
    const [a, b] = [toward(before), toward(after)];
    path += `L${n(a[0])} ${n(a[1])}Q${n(at[0])} ${n(at[1])} ${n(b[0])} ${n(b[1])}`;
  }
  const end = way.at(-1);
  return `${path}L${n(end[0])} ${n(end[1])}`;
}
