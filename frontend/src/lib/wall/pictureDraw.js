/**
 * The wall as a page: its title, the day it is read at, the drawing, a legend and the mark.
 *
 * Written as SVG from what a canvas says it draws (`drawing()`), so the file zooms, prints and
 * keeps its text. Pure: the pictures come in already read, as the data they are written with.
 * Colours are written in, for either theme, because a `var(--…)` means nothing in a file.
 */
import { signatureMarkup } from '../brandMark.js';
import { bidiIsolate } from '../bidi.js';
import { escapeXml, PLATE_FONT, round } from '../plate.js';
import { hueOf } from './peopleFace.js';
import { blend, SIDE_COLOURS, SYMBOL_BOX, symbolMarkup, symbolPaint } from './symbols.js';

/** The app's own tokens for each theme; `pictureDraw.test.js` holds them to `app.css`. */
export const PAINT = Object.freeze({
  dark: {
    'bg-0': '#151515', 'bg-1': '#1c1c1c', 'bg-2': '#252525', 'bg-3': '#2f2f2f', 'text-1': '#e3e3e3', 'text-2': '#9f9f9f', 'text-3': '#6c6c6c',
    accent: '#e8a33d', ok: '#66b578', warn: '#d9a53f', danger: '#d97070',
    'graph-actor': '#7aa2d6', 'graph-asset': '#6fb3a8', 'graph-class': '#bfa14e', 'graph-identifier': '#a892cc',
    'graph-collected': '#c98f6b', 'graph-document': '#8f9aa8', 'graph-place': '#7fb069', 'graph-claim': '#cf8ba0',
  },
  light: {
    'bg-0': '#f5f5f3', 'bg-1': '#ffffff', 'bg-2': '#ffffff', 'bg-3': '#e9e9e6', 'text-1': '#1e1e1e', 'text-2': '#5c5c5c', 'text-3': '#8a8a8a',
    accent: '#e8a33d', ok: '#3f9d5a', warn: '#b5811f', danger: '#c0392b',
    'graph-actor': '#3f6ea8', 'graph-asset': '#2f7f72', 'graph-class': '#85661a', 'graph-identifier': '#6f57a0',
    'graph-collected': '#a35f34', 'graph-document': '#5b6674', 'graph-place': '#4a7f36', 'graph-claim': '#a35470',
  },
});

const PAD = 28;
const LEAST = 620;
const NOTE = { paper: '#e3d8bb', ink: '#2b2618' };

// -- small shapes ----------------------------------------------------------------------------

const attrs = (pairs) => Object.entries(pairs).filter(([, value]) => value !== undefined && value !== null && value !== '')
  .map(([key, value]) => ` ${key}="${escapeXml(typeof value === 'number' ? round(value) : value)}"`).join('');
const rect = (x, y, width, height, more = {}) => `<rect${attrs({ x, y, width, height, ...more })}/>`;
const path = (d, more = {}) => `<path${attrs({ d, fill: 'none', ...more })}/>`;

let ruler;
/** How wide words are: the browser's own answer, or a fair guess where nothing can measure. */
export function wordsWidth(text, size, bold = false) {
  if (ruler === undefined) {
    try {
      ruler = typeof document === 'undefined' ? null : document.createElement('canvas').getContext('2d');
    } catch {
      ruler = null;
    }
  }
  if (!ruler?.measureText) return [...String(text)].length * size * (bold ? 0.58 : 0.54);
  ruler.font = `${bold ? 700 : 400} ${size}px ${PLATE_FONT}`;
  return ruler.measureText(String(text)).width;
}

/** Words cut to a width, the last one left with an ellipsis. */
export function cut(text, room, size, bold = false) {
  const said = String(text ?? '').replace(/\s+/g, ' ').trim();
  if (!said || wordsWidth(said, size, bold) <= room) return said;
  const glyphs = [...said];
  let [low, high] = [0, glyphs.length];
  while (low < high) {
    const middle = Math.ceil((low + high) / 2);
    if (wordsWidth(`${glyphs.slice(0, middle).join('')}…`, size, bold) <= room) low = middle;
    else high = middle - 1;
  }
  return low ? `${glyphs.slice(0, low).join('').trimEnd()}…` : '';
}

/** Words laid on at most `most` lines of a width. */
export function wrap(text, room, size, { bold = false, most = 2 } = {}) {
  const lines = [];
  for (const part of String(text ?? '').split('\n')) {
    let line = '';
    for (const word of part.split(/\s+/).filter(Boolean)) {
      const next = line ? `${line} ${word}` : word;
      if (line && wordsWidth(next, size, bold) > room) {
        lines.push(line);
        line = word;
      } else line = next;
    }
    lines.push(line);
  }
  if (lines.length <= most) return lines.map((line) => cut(line, room, size, bold));
  return [...lines.slice(0, most - 1), lines.slice(most - 1).join(' ')].map((line) => cut(line, room, size, bold));
}

function text(said, x, y, { size = 12, fill, bold = false, anchor, strike = false } = {}) {
  if (!String(said ?? '').trim()) return '';
  return `<text${attrs({ x, y, 'font-size': size, 'font-weight': bold ? 700 : undefined, 'text-anchor': anchor, 'text-decoration': strike ? 'line-through' : undefined, fill })}>${escapeXml(bidiIsolate(said))}</text>`;
}

/** The hue of a name with no picture, as the cards on screen have it, in `#rrggbb`. */
function tintOf(label, family) {
  const channel = (n) => {
    const k = (n + hueOf(label) / 30) % 12;
    return Math.round(255 * (0.46 - 0.34 * 0.46 * Math.max(-1, Math.min(k - 3, 9 - k, 1)))).toString(16).padStart(2, '0');
  };
  return blend(family, `#${channel(0)}${channel(8)}${channel(4)}`, 0.62);
}

// -- the page --------------------------------------------------------------------------------

const STRONG = { 3: 0.82, 2: 0.62, 1: 0.62, 0: 0.62 };

/** How a line is drawn, for what it says of itself: `{ stroke, width, dash }`. */
export function strokeOf(edge, paint, sides) {
  const ink = blend(paint['text-1'], paint['bg-0'], STRONG[edge.confidence] ?? 0.62);
  if (edge.waiting) return { stroke: paint.accent, width: 2.2, dash: '2 6' };
  if (edge.confidence === -1) return { stroke: paint.danger, width: 1.6, dash: '5 6' };
  // over by that day: still said, and drawn as what it was
  if (edge.past) return { stroke: blend(paint['text-1'], paint['bg-0'], 0.36), width: 1.4, dash: '2 5' };
  if (edge.kind === 'line') return { stroke: edge.side > 0 ? paint.ok : edge.side < 0 ? paint.danger : paint['text-3'], width: 2.2, dash: '1 5' };
  if (edge.kind === 'rank') return { stroke: sides[edge.side] ?? paint['text-3'], width: edge.confidence === 3 ? 2 : 1.4, dash: edge.confidence ? (edge.confidence === 1 ? '6 5' : undefined) : '4 5' };
  return { stroke: ink, width: edge.confidence === 3 ? 2.5 : 1.6, dash: edge.confidence === 1 ? '6 5' : undefined };
}

/** The end of a path and the way it arrives, for its arrow head. */
function arrival(d) {
  const at = (d.match(/-?\d+(?:\.\d+)?(?:e-?\d+)?/gi) ?? []).map(Number);
  if (at.length < 4) return null;
  const [px, py, x, y] = at.slice(-4);
  return px === x && py === y ? null : { x, y, angle: (Math.atan2(y - py, x - px) * 180) / Math.PI };
}

/** The box that holds two cards, and the line between them. */
const span = (a, b) => {
  const [x, y] = [Math.min(a.x, b.x), Math.min(a.y, b.y)];
  return { x, y, w: Math.max(a.x + a.w, b.x + b.w) - x, h: Math.max(a.y + a.h, b.y + b.h) - y };
};
export const touches = (a, b) => a.x < b.x + b.w && a.x + a.w > b.x && a.y < b.y + b.h && a.y + a.h > b.y;

/**
 * The page. `cards` holds what each card says: `Map(id → { name, under, type, family, picture,
 * side, arm, echelon, sure, gone, free })`, `picture` a data address or nothing. `region` is the
 * part of the wall to draw, all of it without. `both(edge)` answers whether a tie reads the same
 * from either end. Answers `{ svg, width, height }`.
 */
export function wallPage({ drawing, region = null, cards, theme = 'dark', title = '', lines = [], both = () => false, forces = false, bare = false }) {
  const paint = PAINT[theme] ?? PAINT.dark;
  const sides = SIDE_COLOURS[theme] ?? SIDE_COLOURS.dark;
  const box = region ?? drawing.box ?? { x: 0, y: 0, w: LEAST, h: 200 };
  const shown = drawing.cards.filter((card) => touches(card, box));
  const zones = drawing.zones.filter((zone) => touches(zone, box));
  const at = new Map(drawing.cards.map((card) => [card.id, card]));
  // what is cut out of the picture is not written in the file either, the words of a line included
  const edges = drawing.edges.filter((edge) => at.has(edge.from) && at.has(edge.to) && touches(span(at.get(edge.from), at.get(edge.to)), box));
  const clips = [];
  const clip = (shape) => {
    clips.push(`<clipPath id="cut${clips.length}">${shape}</clipPath>`);
    return `url(#cut${clips.length - 1})`;
  };

  const body = [
    ...zones.map((zone) => {
      const tint = zone.tint ? paint[`graph-${zone.tint}`] : sides[zone.side] ?? paint['text-3'];
      return rect(zone.x, zone.y, zone.w, zone.h, { rx: 10, fill: blend(tint, paint['bg-0'], 0.07), stroke: blend(tint, paint['bg-0'], 0.45) });
    }),
    ...edges.map((edge) => {
      const { stroke, width, dash } = strokeOf(edge, paint, sides);
      const head = edge.kind === 'rank' || edge.kind === 'couple' || both(edge) ? null : arrival(edge.path);
      return path(edge.path, { stroke, 'stroke-width': width, 'stroke-dasharray': dash, 'stroke-linecap': 'round', 'stroke-linejoin': 'round' })
        + (head ? path('M-8 -4.2L0 0L-8 4.2', { stroke, 'stroke-width': 1.6, 'stroke-linecap': 'round', 'stroke-linejoin': 'round', transform: `translate(${round(head.x)} ${round(head.y)}) rotate(${round(head.angle)})` }) : '');
    }),
    ...shown.map((card) => cardMarkup(card, cards.get(card.id) ?? {}, { paint, sides, theme, clip })),
    ...edges.filter((edge) => touches({ x: edge.lx - 100, y: edge.ly - 11, w: 200, h: 22 }, box)).map((edge) => labelMarkup(edge, paint)),
    ...zones.filter((zone) => zone.title).map((zone) => {
      // a force is a heading inside its ground, a group on a free wall a label on its edge
      if (forces) {
        const left = zone.x + (zone.picture ? 64 : 18);
        const room = zone.x + zone.w - 18 - left;
        return (zone.picture ? face(zone, zone.x + 14, zone.y + 10, 42, 42, { paint, clip }) : '')
          + text(cut(zone.title, room, 19, true), left, zone.y + 34, { size: 19, bold: true, fill: paint['text-1'] })
          + (zone.under ? tally(zone.under, left, zone.y + 38, room, 12, paint, false) : '');
      }
      const said = cut(zone.title, zone.w - 44, 11.5, true);
      const w = wordsWidth(said, 11.5, true) + 18;
      return rect(zone.x + 12, zone.y - 12, w, 23, { rx: 11.5, fill: paint['bg-1'], stroke: blend(paint['text-3'], paint['bg-1'], 0.6) })
        + text(said, zone.x + 21, zone.y + 4, { size: 11.5, bold: true, fill: paint['text-2'] });
    }),
  ].join('\n');

  if (bare) {
    const frame = `<svg xmlns="http://www.w3.org/2000/svg" width="${round(box.w)}" height="${round(box.h)}" viewBox="${[box.x, box.y, box.w, box.h].map(round).join(' ')}" font-family="${escapeXml(PLATE_FONT)}">`;
    return { svg: `${frame}<defs>${clips.join('')}</defs>${rect(box.x, box.y, box.w, box.h, { fill: paint['bg-0'] })}${body}</svg>`, width: box.w, height: box.h };
  }

  const width = Math.round(Math.max(LEAST, box.w + PAD * 2));
  const head = [];
  let y = PAD;
  for (const line of wrap(title || 'Wall', width - PAD * 2, 22, { bold: true })) {
    y += 22;
    head.push(text(line, PAD, y, { size: 22, bold: true, fill: paint['text-1'] }));
    y += 5;
  }
  for (const line of lines.filter(Boolean)) {
    y += 16;
    head.push(text(cut(line, width - PAD * 2, 13), PAD, y, { size: 13, fill: paint['text-2'] }));
    y += 3;
  }
  const top = y + 20;
  const left = Math.round((width - box.w) / 2);
  const under = top + box.h + 20;
  const legend = legendMarkup(legendOf({ edges, shown, cards }), { paint, sides, top: under, width: width - PAD * 2 - 170 });
  const height = Math.round(under + Math.max(legend.height, 26) + PAD - 6);
  // drawn whole, the line around a force at the edge keeps its full width
  const edge = region ? 0 : 2;
  const window = clip(rect(box.x - edge, box.y - edge, box.w + edge * 2, box.h + edge * 2));
  return {
    svg: [
      `<svg xmlns="http://www.w3.org/2000/svg" width="${width}" height="${height}" viewBox="0 0 ${width} ${height}" font-family="${escapeXml(PLATE_FONT)}">`,
      `<defs>${clips.join('')}</defs>`,
      rect(0, 0, width, height, { fill: paint['bg-0'] }),
      ...head,
      `<g transform="translate(${round(left - box.x)} ${round(top - box.y)})"><g clip-path="${window}">`, body, '</g></g>',
      legend.svg,
      signatureMarkup(width - PAD, height - PAD - 4, { height: 22, ink: paint['text-1'] }),
      '</svg>',
    ].filter(Boolean).join('\n'),
    width, height,
  };
}

function labelMarkup(edge, paint) {
  if (!edge.label || edge.kind === 'rank') return '';
  const said = cut(edge.label, 172, 11);
  const dots = edge.confidence > 0 && !edge.waiting ? edge.confidence : 0;
  const w = wordsWidth(said, 11) + 18 + (dots ? 25 : 0) + (edge.disputed ? 13 : 0);
  const x = edge.lx - w / 2;
  const out = edge.confidence === -1;
  const ink = edge.past ? paint['text-2'] : out || edge.side < 0 ? paint.danger : edge.side > 0 ? paint.ok : paint['text-1'];
  const from = x + 9 + (edge.disputed ? 13 : 0);
  return rect(x, edge.ly - 11, w, 22, { rx: 11, fill: paint['bg-1'], stroke: edge.waiting ? paint.accent : blend(paint['text-1'], paint['bg-1'], 0.22), 'stroke-dasharray': edge.waiting || edge.kind === 'line' ? '3 3' : undefined })
    + (edge.disputed ? text('!', x + 10, edge.ly + 4, { size: 12, bold: true, fill: paint.accent }) : '')
    + text(said, from, edge.ly + 3.8, { size: 11, fill: ink, strike: out })
    + (dots ? [1, 2, 3].map((step) => `<circle${attrs({ cx: x + w - 26 + step * 6.5, cy: edge.ly, r: 2.2, fill: step <= dots ? paint['text-1'] : 'none', stroke: step <= dots ? undefined : paint['text-3'] })}/>`).join('') : '');
}

// -- a card ----------------------------------------------------------------------------------

/** A hidden name: a bar where it was, and nothing of it in the file. */
const bar = (x, y, w, h, paint, middle) => rect(middle ? x - w / 2 : x, y - h + 2, w, h, { rx: 3, fill: blend(paint['text-1'], paint['bg-2'], 0.5) });

function words(said, x, y, room, size, paint, { bold = false, most = 1, middle = false, fill, strike = false } = {}) {
  if (said === null) return { svg: bar(x, y + size, Math.min(room, 78), size, paint, middle), bottom: y + size + 3 };
  const lines = wrap(said, room, size, { bold, most });
  let at = y;
  const svg = lines.map((line) => {
    at += size * 1.22;
    return text(line, x, at, { size, bold, fill: fill ?? (bold ? paint['text-1'] : paint['text-2']), anchor: middle ? 'middle' : undefined, strike });
  }).join('');
  return { svg, bottom: at + 2 };
}

/** The picture of a card in a box, a crest whole, or what stands for it: the letters of a name, the icon of a thing. */
function face(card, x, y, w, h, { paint, clip }, circle = false) {
  const shape = circle ? `<circle${attrs({ cx: x + w / 2, cy: y + h / 2, r: Math.min(w, h) / 2 })}/>` : rect(x, y, w, h, { rx: 7 });
  if (card.picture) return `<image${attrs({ x, y, width: w, height: h, preserveAspectRatio: card.type === 'organization' ? 'xMidYMid meet' : 'xMidYMid slice', 'clip-path': clip(shape), href: card.picture })}/>`;
  const tint = tintOf(card.label ?? card.name, paint[`graph-${card.family}`] ?? paint['graph-actor']);
  const ground = shape.replace('/>', `${attrs({ fill: blend(tint, paint['bg-1'], 0.2) })}/>`);
  if (card.icon) {
    const scale = (Math.min(w, h) * 0.56) / 24;
    return ground + path(card.icon, { fill: 'none', stroke: tint, 'stroke-width': 1.7, 'stroke-linecap': 'round', 'stroke-linejoin': 'round', transform: `translate(${round(x + w / 2 - 12 * scale)} ${round(y + h / 2 - 12 * scale)}) scale(${round(scale)})` });
  }
  const letters = card.name === null ? '' : card.letters ?? '';
  const size = Math.min(w, h) * (letters.length > 2 ? 0.3 : 0.4);
  return ground + text(letters, x + w / 2, y + h / 2 + size * 0.36, { size, bold: true, fill: tint, anchor: 'middle' });
}

/** What a unit had, its losses in the colour of a loss: "36 seen · 10 lost". */
function tally(said, x, y, room, size, paint, gone) {
  const lost = !gone && said ? /^(.*?)(\d[\d ,.]* lost)$/.exec(said) : null;
  if (!lost || wordsWidth(said, size) > room) return words(said, x, y, room, size, paint, { fill: gone ? paint.danger : undefined }).svg;
  return text(said, x, y + size * 1.22, { size, fill: paint['text-2'] }).replace(escapeXml(lost[2]), `<tspan fill="${paint.danger}">${escapeXml(lost[2])}</tspan>`);
}

function cardMarkup(box, card, { paint, sides, theme, clip }) {
  const { x, y, w, h } = box;
  if (card.free) return freeMarkup(box, card, paint);
  if (card.ghost) {
    return rect(x, y, w, h, { rx: Math.min(8, h / 2), fill: paint['bg-0'], stroke: blend(paint['text-1'], paint['bg-0'], 0.3), 'stroke-dasharray': '4 4' })
      + text(cut(card.name, w - 8, 11), x + w / 2, y + h / 2 + 3.8, { size: 11, fill: paint['text-2'], anchor: 'middle' });
  }
  const shape = box.shape ?? (box.kind === 'unit' ? 'unit' : box.kind);
  const line = card.sure === false ? '5 4' : undefined;
  const unit = shape === 'unit';
  const pill = shape === 'account' || shape === 'chip';
  const edge = unit && sides[card.side] ? blend(sides[card.side], paint['bg-2'], 0.5) : blend(paint['text-1'], paint['bg-2'], 0.24);
  const corner = pill ? h / 2 : 8;
  const draw = { paint, clip };
  const out = [];
  const ground = rect(x, y, w, h, { rx: corner, fill: paint['bg-2'], stroke: edge, 'stroke-dasharray': line });

  if (shape === 'place') {
    const disc = Math.min(92, w);
    const left = x + (w - disc) / 2;
    const tint = paint['graph-place'];
    out.push(card.picture ? face(card, left, y, disc, disc, draw, true) : `<circle${attrs({ cx: x + w / 2, cy: y + disc / 2, r: disc / 2, fill: blend(tint, paint['bg-1'], 0.13) })}/>${path('M0 -18v11M0 7v11M-18 0h11M7 0h11', { stroke: paint['text-1'], 'stroke-width': 1.7, transform: `translate(${round(x + w / 2)} ${round(y + disc / 2)})` })}`);
    out.push(`<circle${attrs({ cx: x + w / 2, cy: y + disc / 2, r: disc / 2, fill: 'none', stroke: tint, 'stroke-width': 2, 'stroke-dasharray': card.placed === false ? '5 4' : undefined })}/>`);
    const name = words(card.name, x + w / 2, y + disc + 6, w + 20, 12.5, paint, { bold: true, middle: true });
    out.push(name.svg, words(card.under ?? '', x + w / 2, name.bottom, w + 20, 10.5, paint, { middle: true }).svg);
    return out.join('');
  }
  out.push(ground);
  if (h > w || shape === 'picture' || shape === 'asset') {
    const foot = shape === 'asset' || shape === 'picture' ? 32 : Math.max(46, h * 0.34);
    out.push(face(card, x + 1, y + 1, w - 2, h - foot - 1, draw));
    const name = words(card.name, x + w / 2, y + h - foot + (foot > 40 ? 4 : 0), w - 14, 12.5, paint, { bold: true, middle: true, most: shape === 'person' && !card.under ? 2 : 1, strike: card.gone });
    out.push(name.svg, words(card.under ?? '', x + w / 2, name.bottom, w - 14, foot > 40 ? 10.5 : 9.5, paint, { middle: true }).svg);
  } else {
    let left = x + (pill ? 7 : 9);
    if (unit) {
      const size = Math.min(62, h - 14);
      out.push(`<svg${attrs({ x: left - 3, y: y + (h - size) / 2, width: size, height: size, viewBox: SYMBOL_BOX })}>${symbolMarkup({ side: card.side, arm: card.arm, echelon: card.echelon, sure: card.sure !== false, gone: card.gone, size }, symbolPaint(card.side, theme))}</svg>`);
      left += size + 3;
    } else if (shape !== 'chip') {
      const size = Math.min(44, h - (pill ? 14 : 16));
      out.push(face(card, left, y + (h - size) / 2, size, size, draw, pill || shape === 'person'));
      left += size + 9;
    } else left += 7;
    const lead = card.lead ?? null;
    const crest = unit && card.picture ? 28 : 0;
    const shot = lead?.picture ? h - 18 : 0;
    const room = x + w - left - 10 - (crest ? crest + 5 : 0) - (shot ? shot * 0.86 + 5 : 0);
    const two = Boolean(card.under);
    const most = h > 70 && !lead ? 2 : 1;
    const high = wrap(card.name ?? '', room, 13, { bold: true, most }).length * 15.9 + (two ? 14 : 0) + (lead ? 15 : 0);
    const name = words(card.name, left, y + (h - high) / 2 - 1, room, 13, paint, { bold: shape !== 'chip', most, strike: card.gone, fill: paint['text-1'] });
    // a role that has no room whole is left out: the name says who it is
    const ranked = lead && [lead.name, lead.role].filter(Boolean).join(' · ');
    const who = lead ? words(lead.name === null || wordsWidth(ranked, 11.5) <= room ? lead.name && ranked : lead.name, left, name.bottom, room, 11.5, paint) : name;
    out.push(name.svg, lead ? who.svg : '', tally(card.under ?? '', left, who.bottom, room, 11, paint, card.gone));
    if (shot) out.push(face(lead, x + w - shot * 0.86 - 9, y + 9, shot * 0.86, shot, draw));
    if (crest) out.push(face(card, x + w - crest - 8 - (shot ? shot * 0.86 + 5 : 0), y + (h - crest) / 2, crest, crest, draw));
  }
  if (box.folded?.count) {
    const said = `${box.folded.count} under it${box.folded.lost ? ` · ${box.folded.lost} lost` : ''}`;
    const wide = wordsWidth(said, 10.5, true) + 16;
    out.push(rect(x + w - wide - 10, y + h - 10, wide, 20, { rx: 10, fill: paint['bg-3'], stroke: edge }), text(said, x + w - wide - 2, y + h + 3.6, { size: 10.5, bold: true, fill: box.folded.lost ? paint.danger : paint['text-1'] }));
  }
  return out.join('');
}

/** Where a theory stands, as its card says it: one that was dropped never leaves the wall as a live one. */
const STANDS = { open: 'Theory', leading: 'Theory, the likeliest so far', dropped: 'Theory, dropped' };

function freeMarkup({ x, y, w, h }, card, paint) {
  const theory = card.free === 'theory';
  const dropped = theory && card.state === 'dropped';
  const ink = dropped ? paint['text-3'] : theory ? paint['text-1'] : NOTE.ink;
  const size = theory ? 13.5 : 12.5;
  const lines = wrap(card.name, w - 28, size, { bold: theory, most: Math.max(1, Math.floor((h - (theory ? 34 : 20)) / 18)) });
  return rect(x, y, w, h, theory
    ? { rx: 8, fill: dropped ? paint['bg-1'] : blend(paint.accent, paint['bg-1'], 0.07), stroke: dropped ? paint['text-3'] : blend(paint.accent, paint['bg-1'], 0.7), 'stroke-width': 1.5 }
    : { rx: 2, fill: NOTE.paper })
    + (theory ? text(STANDS[card.state] ?? STANDS.open, x + 13, y + 19, { size: 10.5, bold: true, fill: dropped ? ink : paint.accent }) : '')
    + lines.map((line, i) => text(line, x + 14, y + (theory ? 38 : 25) + i * 18, { size, bold: theory, fill: ink, strike: dropped })).join('');
}

// -- the legend ------------------------------------------------------------------------------

/** What needs explaining on this page, and nothing else: `[{ line | side | mark, label }]`. */
export function legendOf({ edges, shown, cards }) {
  const out = [];
  const ties = edges.filter((edge) => edge.kind !== 'line' && !edge.waiting && !edge.past);
  const rank = ties.length && ties.every((edge) => edge.kind === 'rank' || edge.kind === 'couple');
  const kind = rank ? 'rank' : 'tie';
  const has = (sure) => ties.some((edge) => (edge.confidence ?? 0) === sure);
  if (has(3)) out.push({ line: { kind, confidence: 3 }, label: 'Certain' });
  if (rank) {
    if (has(2)) out.push({ line: { kind, confidence: 2 }, label: 'Probable' });
  } else if (has(2) || has(0)) out.push({ line: { kind, confidence: 2 }, label: has(2) && has(0) ? 'Probable, or not rated' : has(2) ? 'Probable' : 'Not rated' });
  if (has(1)) out.push({ line: { kind, confidence: 1 }, label: 'Possible' });
  if (rank && has(0)) out.push({ line: { kind, confidence: 0 }, label: 'Not rated' });
  if (has(-1)) out.push({ line: { kind, confidence: -1 }, label: 'Ruled out' });
  if (edges.some((edge) => edge.past)) out.push({ line: { past: true }, label: 'Over by that day' });
  if (edges.some((edge) => edge.waiting)) out.push({ line: { waiting: true }, label: 'Proposed, not checked' });
  if (edges.some((edge) => edge.kind === 'line')) out.push({ line: { kind: 'line' }, label: 'Drawn on this wall only' });
  if (edges.some((edge) => edge.disputed && edge.label)) out.push({ mark: '!', label: 'Two answers' });
  const drawn = shown.map((card) => ({ box: card, card: cards.get(card.id) ?? {} }));
  const units = drawn.filter(({ box }) => box.kind === 'unit' || box.shape === 'unit');
  for (const [side, label] of [['friend', 'Friendly'], ['hostile', 'Hostile'], ['neutral', 'Neutral'], ['unknown', 'Side not known']]) {
    if (units.some(({ card }) => (card.side ?? 'unknown') === side)) out.push({ side, label });
  }
  return out;
}

function legendMarkup(entries, { paint, sides, top, width }) {
  let [x, y] = [PAD, top + 12];
  const out = [];
  for (const entry of entries) {
    const w = 34 + wordsWidth(entry.label, 11.5) + 22;
    if (x > PAD && x + w > PAD + width) [x, y] = [PAD, y + 21];
    if (entry.line) {
      const { stroke, width: thick, dash } = strokeOf(entry.line, paint, sides);
      out.push(path(`M${round(x)} ${round(y - 4)}h26`, { stroke, 'stroke-width': thick, 'stroke-dasharray': dash, 'stroke-linecap': 'round' }));
    } else if (entry.side) out.push(`<svg${attrs({ x: x + 2, y: y - 15, width: 22, height: 22, viewBox: SYMBOL_BOX })}>${symbolMarkup({ side: entry.side, size: 60 }, symbolPaint(entry.side, sides === SIDE_COLOURS.light ? 'light' : 'dark'))}</svg>`);
    else out.push(text(entry.mark, x + 11, y, { size: 13, bold: true, fill: paint.accent }));
    out.push(text(entry.label, x + 34, y, { size: 11.5, fill: paint['text-2'] }));
    x += w;
  }
  return { svg: out.join('\n'), height: entries.length ? y - top + 6 : 0 };
}
