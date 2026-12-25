/**
 * The cards of the People wall: what each is drawn as, how large, and where a new one lands.
 *
 * Every card has a size known before it is drawn, so a tie can be aimed at its edge, the screen
 * can leave out what is not on it, and a wall of 300 cards never waits for the page to measure.
 */
import { entityFamily } from '../entityTypes.svelte.js';
import { mediaKindOf } from '../entityIcon.js';
import { readArm, readEchelon } from './echelon.js';

const ASSETS = new Set(['vehicle', 'vessel', 'aircraft', 'structure']);
const PICTURED = new Set(['media', 'capture', 'collage', 'map-plate', 'horizon-view']);
const IDENTIFIERS = new Set(['account', 'email', 'phone', 'domain', 'ip', 'network']);

/** The types a card can be made of by typing a name, in the order they are offered. */
export const MADE = Object.freeze(['person', 'organization', 'account', 'phone', 'vehicle', 'place']);
/** The rest of them, behind "More". */
export const MADE_MORE = Object.freeze(['vessel', 'aircraft', 'structure', 'email', 'domain', 'ip', 'equipment-type']);

/** What makes an organization a unit of a force: how large it is, what it does, or its place in one drawn here. */
export function isUnit(entity, spec = null) {
  if (entity?.type !== 'organization') return false;
  if (entity.attrs?.arm || entity.attrs?.echelon) return true;
  const { roots = [], loose = [], sides = {} } = spec?.orbat ?? {};
  return entity.id in sides || roots.includes(entity.id) || loose.includes(entity.id);
}

/** How a card is drawn: `person`, `unit`, `organization`, `account`, `chip`, `asset`, `place`, `picture` or `doc`. */
export function shapeOf(entity, spec = null) {
  const type = entity?.type;
  if (type === 'person' || type === 'place' || type === 'account') return type;
  if (type === 'organization') return isUnit(entity, spec) ? 'unit' : 'organization';
  if (IDENTIFIERS.has(type)) return 'chip';
  if (ASSETS.has(type)) return 'asset';
  if (PICTURED.has(type) && (entity.picture || ['image', 'video'].includes(mediaKindOf(entity)))) return 'picture';
  return 'doc';
}

const SIZES = {
  person: [128, 156], unit: [236, 76], organization: [208, 64], account: [188, 46], chip: [172, 38],
  asset: [184, 112], place: [128, 138], picture: [200, 134], doc: [208, 60], theory: [216, 122],
};
export const NOTE_WIDTH = 184;

/** A note grows with its words: its height is read off them, never off the page. */
function noteHeight(text, width, { line, letter, pad, least, most }) {
  const room = Math.max(6, Math.floor((width - 28) / letter));
  let lines = 0;
  for (const part of String(text ?? '').split('\n')) {
    let left = 0;
    lines += 1;
    for (const word of part.split(/\s+/)) {
      if (left && left + word.length > room) {
        lines += 1;
        left = 0;
      }
      left += word.length + 1;
      while (left > room + 1) {
        lines += 1;
        left -= room;
      }
    }
  }
  return Math.max(least, Math.min(most, lines * line + pad));
}

export function sizeOf(card) {
  if (card.kind === 'note') {
    const w = card.w ?? NOTE_WIDTH;
    return { w, h: noteHeight(card.text, w, { line: 18, letter: 6.9, pad: 30, least: 76, most: 330 }) };
  }
  if (card.kind === 'theory') {
    const w = card.w ?? SIZES.theory[0];
    return { w, h: noteHeight(card.text, w, { line: 18.5, letter: 7.6, pad: 104, least: SIZES.theory[1], most: 260 }) };
  }
  const [w, h] = SIZES[card.shape] ?? SIZES.doc;
  return { w, h };
}

/** Where a tie is aimed at: a place is its disc, and the name under it is not to be written over. */
export const PLACE_DISC = 92;
export function coreOf(box) {
  if (box.shape !== 'place') return { ...box, round: false };
  const wide = Math.min(box.w, (box.entity?.label?.length ?? 99) * 7.8 + 12);
  return {
    x: box.x + (box.w - PLACE_DISC) / 2, y: box.y, w: PLACE_DISC, h: PLACE_DISC, round: true,
    name: { x: box.x + (box.w - wide) / 2, y: box.y + PLACE_DISC, w: wide, h: box.h - PLACE_DISC },
  };
}

/** Whether a card has its place: one a program put on a wall has none until it is laid out (`seats`). */
export const isPlaced = (at) => Number.isFinite(at?.x) && Number.isFinite(at?.y);

/**
 * Every card of a wall as it is laid out: `[{ id, shape | kind, entity?, free?, x, y, w, h }]`.
 * A card whose entity left the case is not drawn; its place waits, for the Trash may give it back.
 */
export function cardsOf(spec, entities) {
  const cards = [];
  for (const [id, at] of Object.entries(spec.people.cards)) {
    const entity = entities[id];
    if (!entity || !isPlaced(at)) continue;
    const shape = shapeOf(entity, spec);
    cards.push({ id, shape, entity, x: at.x, y: at.y, ...sizeOf({ shape }) });
  }
  for (const free of spec.people.free) if (isPlaced(free)) cards.push({ id: free.id, shape: free.kind, kind: free.kind, free, x: free.x, y: free.y, ...sizeOf(free) });
  return cards;
}

const PHONE = /^\+?\d[\d ().-]{5,}$/;
const PLATE = /^(?=.*\d)(?=.*[A-Z])[A-Z0-9]{1,4}(?:[ -][A-Z0-9]{1,5}){1,3}$/;
/** Words only a company, an office or a force has in its name. */
const GROUPS = new RegExp(`\\b(?:${[
  'ltd|limited|llc|llp|plc|inc|corp|corporation|gmbh|kg|ag|sarl|sas|spa|srl|bv|nv|oy|ab|oao|ooo|zao|jsc|pjsc|pvt|co',
  'company|companies|group|groupe|holdings?|enterprises?|industries|partners|associates|ventures|investments?|consulting|services|solutions|systems|technologies|labs?|studios?',
  'freight|shipping|logistics|transport|transports|airlines?|airways|aviation|marine|maritime|shipyards?|motors|engineering|construction|petroleum|energy|mining|steel|pharma|telecom|trading|exports?|imports?|traders|wholesale|bank|insurance|securities',
  'ministry|department|directorate|bureau|agency|authority|administration|commission|committee|council|embassy|consulate|parliament|senate|police|customs|coast guard|intelligence',
  'army|navy|air force|brigade|battalion|regiment|division|corps|squadron|platoon|battery|militia|front|battlegroup|task force|command',
  'foundation|institute|university|college|academy|association|federation|society|union|party|movement|league|club|network|archives?|press|news|gazette|media',
].join('|')})\\b`, 'i');
const PLACES = /\b(pass|bridge|barracks|station|road|street|lane|avenue|village|square|airfield|airport|base|port|harbour|harbor|market|farm|camp|valley|river)\b/i;

/** Decimal coordinates typed as a name, or null. */
export function coordsIn(text) {
  const at = /^\s*(-?\d{1,2}(?:\.\d+)?)\s*°?\s*[,; ]\s*(-?\d{1,3}(?:\.\d+)?)\s*°?\s*$/.exec(text ?? '');
  if (!at || !/\./.test(text)) return null;
  const [lat, lon] = [Number(at[1]), Number(at[2])];
  return Math.abs(lat) <= 90 && Math.abs(lon) <= 180 ? { lat, lon } : null;
}

/** What a typed line most likely names. The analyst can pick another. */
export function guessType(text) {
  const said = String(text ?? '').trim();
  if (/^@\S/.test(said)) return 'account';
  if (/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(said)) return 'email';
  if (coordsIn(said)) return 'place';
  if (/^(?:\d{1,3}\.){3}\d{1,3}$/.test(said)) return 'ip';
  if (PHONE.test(said) && said.replace(/\D/g, '').length >= 7) return 'phone';
  if (/^[a-z0-9-]+(\.[a-z0-9-]+)*\.[a-z]{2,}$/.test(said)) return 'domain';
  if (PLATE.test(said)) return 'vehicle';
  if (/\?$/.test(said) || said.split(/\s+/).length > 7) return 'note';
  if (GROUPS.test(said)) return 'organization';
  if (PLACES.test(said)) return 'place';
  return 'person';
}

/** What a typed name is filed as: `{ type, label, attrs }`. */
export function entityFor(text, type = guessType(text)) {
  const label = String(text).trim().slice(0, 300);
  const at = type === 'place' ? coordsIn(label) : null;
  // a number makes "41st Brigade" a unit, where a sales division is a company's
  const unit = type === 'organization' && /\d/.test(label) && readEchelon(label) ? { echelon: readEchelon(label), ...(readArm(label) && { arm: readArm(label) }) } : null;
  const plate = type === 'vehicle' && PLATE.test(label) ? { plate: label } : null;
  return { type, label, attrs: { ...at, ...plate, ...unit } };
}

/** Between two cards, the room the words of their tie take: a dated one is on two lines. */
export const APART = Object.freeze({ x: 104, y: 52 });

/** Where a card let go near the one it is tied to stands: there, or just far enough off for the words between them. */
export function standOff(from, at, size) {
  const middle = { x: from.x + from.w / 2, y: from.y + from.h / 2 };
  const [dx, dy] = [at.x - middle.x, at.y - middle.y];
  const share = Math.min(((from.w + size.w) / 2 + APART.x) / Math.abs(dx || 1e-6), ((from.h + size.h) / 2 + APART.y) / Math.abs(dy || 1e-6));
  return share <= 1 ? at : { x: middle.x + dx * share, y: middle.y + dy * share };
}

/** The nearest free spot to a point for a card of that size, `near` apart from the others: a number, or `{ x, y }`. */
export function freeSpot(at, size, boxes, near = 36) {
  const { x: aside, y: above } = typeof near === 'number' ? { x: near, y: near } : near;
  const clear = (box) => !boxes.some((other) => box.x < other.x + other.w + aside && box.x + box.w + aside > other.x && box.y < other.y + other.h + above && box.y + box.h + above > other.y);
  const spot = (x, y) => ({ x: Math.round(x - size.w / 2), y: Math.round(y - size.h / 2), w: size.w, h: size.h });
  for (let ring = 0; ring < 90; ring += 1) {
    const seats = ring ? 6 + ring * 4 : 1;
    for (let i = 0; i < seats; i += 1) {
      const angle = (i / seats) * Math.PI * 2 + 0.35;
      const box = spot(at.x + Math.cos(angle) * ring * 34, at.y + Math.sin(angle) * ring * 26);
      if (clear(box)) return { x: box.x, y: box.y };
    }
  }
  const { x, y } = spot(at.x, at.y);
  return { x, y };
}

/**
 * A dragged box caught by the lines of the others: `{ dx, dy, guides }`, what to add to it and the
 * lines to show. Edges answer edges and middles middles, within `reach`.
 */
export function snap(box, others, reach) {
  const best = { x: null, y: null };
  const try1 = (axis, mine, theirs, other) => {
    const off = theirs - mine;
    if (Math.abs(off) > reach) return;
    if (!best[axis] || Math.abs(off) < Math.abs(best[axis].off) - 0.01) best[axis] = { off, at: theirs, with: [other] };
    else if (Math.abs(off - best[axis].off) < 0.01 && theirs === best[axis].at) best[axis].with.push(other);
  };
  for (const other of others) {
    // only what is near enough to be looked at together
    if (Math.abs(other.x - box.x) > 900 || Math.abs(other.y - box.y) > 700) continue;
    for (const share of [0.5, 0, 1]) {
      try1('x', box.x + box.w * share, other.x + other.w * share, other);
      try1('y', box.y + box.h * share, other.y + other.h * share, other);
    }
  }
  const [dx, dy] = [best.x?.off ?? 0, best.y?.off ?? 0];
  const moved = { ...box, x: box.x + dx, y: box.y + dy };
  const guides = [];
  if (best.x) {
    const all = [moved, ...best.x.with];
    guides.push({ axis: 'x', at: best.x.at, from: Math.min(...all.map((b) => b.y)) - 14, to: Math.max(...all.map((b) => b.y + b.h)) + 14 });
  }
  if (best.y) {
    const all = [moved, ...best.y.with];
    guides.push({ axis: 'y', at: best.y.at, from: Math.min(...all.map((b) => b.x)) - 14, to: Math.max(...all.map((b) => b.x + b.w)) + 14 });
  }
  return { dx, dy, guides };
}

/** The frame of a group: round its cards, with room for its name. */
export function frameOf(boxes) {
  if (!boxes.length) return null;
  const left = Math.min(...boxes.map((b) => b.x)) - 18;
  const top = Math.min(...boxes.map((b) => b.y)) - 24;
  const right = Math.max(...boxes.map((b) => b.x + b.w)) + 18;
  const bottom = Math.max(...boxes.map((b) => b.y + b.h)) + 18;
  return { x: left, y: top, w: right - left, h: bottom - top };
}

/** The nearest card in a direction, for the arrow keys. */
export function nextCard(from, cards, [dx, dy]) {
  const middle = (box) => ({ x: box.x + box.w / 2, y: box.y + box.h / 2 });
  const at = middle(from);
  let best = null;
  for (const card of cards) {
    if (card.id === from.id) continue;
    const to = middle(card);
    const [ahead, aside] = dx ? [(to.x - at.x) * dx, Math.abs(to.y - at.y)] : [(to.y - at.y) * dy, Math.abs(to.x - at.x)];
    // what stands more beside than before is another direction's
    if (ahead <= 4 || aside > ahead * 2.5) continue;
    const cost = ahead + aside * 2.2;
    if (!best || cost < best.cost) best = { card, cost };
  }
  return best?.card ?? null;
}

/** The colour of a card's family, as the Graph and the lists have it. */
export const familyColour = (type) => `var(--graph-${entityFamily(type) ?? 'document'}, var(--text-2))`;
