/**
 * The wall as a picture: what goes on the page, the faces read and blurred, the file.
 *
 * The drawing is the canvas's own (`drawing()`), written out by `pictureDraw.js`. What is hidden
 * is hidden in the file: a face is blurred in its pixels before it is written, and a name or a
 * home is not written at all, neither on its card nor in the words of another.
 */
import { paths } from '../../components/Icon.svelte';
import { MAX_SLUG, slugify } from '../naming.js';
import { entityIcon } from '../entityIcon.js';
import { entityFamily } from '../entityTypes.svelte.js';
import { fileUrl } from '../fileUrl.js';
import { dayText, endOf, sideOf, tieOf } from './cardFacts.js';
import { heldAt, STATES } from './day.js';
import { homeHider, homesOf } from './homes.js';
import { initials, isUnknown } from './peopleFace.js';
import { unitKind } from './symbols.js';
import { touches, wallPage } from './pictureDraw.js';

export const VIEWS = Object.freeze({ people: 'People and links', orbat: 'Order of battle', family: 'Family tree' });
/** Whose name says who somebody is. */
const PRIVATE = new Set(['person', 'account', 'phone', 'email']);
/** Crests are drawn as they are: everything else may show a face. */
const CREST = new Set(['organization', 'equipment-type']);
/** Those a name says; the others are told by what they are (`tools/wall/Face.svelte`). */
const NAMED = new Set(['person', 'organization', 'account']);
const HIDDEN = '•••';
/** A picture is written at twice its size on a card, small enough for a wall of hundreds of them. */
const EDGE = 260;
const BLURRED = 9;

/** Takes the names of people out of any words: whole, and each part of them long enough to tell. */
export function hider(entities) {
  const parts = new Set();
  for (const entity of entities) {
    for (const name of [entity.label, ...String(entity.attrs?.aliases ?? '').split(/[,;\n]/)]) {
      const said = String(name ?? '').trim();
      if (said.length > 1) parts.add(said);
      for (const word of said.split(/[\s,()"“”]+/)) if ([...word].length > 3) parts.add(word);
    }
  }
  if (!parts.size) return (text) => text;
  const escaped = [...parts].sort((a, b) => b.length - a.length).map((part) => part.replace(/[.*+?^${}()|[\]\\]/g, '\\$&'));
  const any = new RegExp(`(?<![\\p{L}\\p{N}])(?:${escaped.join('|')})(?![\\p{L}\\p{N}])`, 'giu');
  return (text) => (text ? String(text).replace(any, HIDDEN).replace(/•••(?:[\s.'-]+•••)+/g, HIDDEN) : text);
}

/** Under this height a unit's card has no room for who leads it, on screen as here. */
const TALL = 80;
/** Who leads a unit that day, as its card shows them: `{ name, label, role, type, path, picture }`. */
function leaderOf({ facts, day, state }, id, names, hide) {
  const leader = state.scene.entities[heldAt(facts, 'led-by', id, day)?.target];
  if (!leader) return null;
  return { name: names ? leader.label : null, label: leader.label, role: hide(leader.attrs?.role ?? ''), type: leader.type, path: leader.picture ?? null, picture: null };
}

/** What each card of the drawing says: `Map(id → …)`, as `pictureDraw.wallPage` reads it. */
export function cardsOfDrawing(wall, drawing, { names = true, homes = null, hide = (text) => text } = {}) {
  const { facts, day } = wall;
  const { scene, spec } = wall.state;
  const free = new Map((spec.people?.free ?? []).map((card) => [card.id, card]));
  return new Map(drawing.cards.map((box) => {
    const own = free.get(box.id);
    if (own) return [box.id, { free: own.kind, name: hide(own.text), state: own.state }];
    const entity = scene.entities[box.id];
    // a label the canvas draws for nobody of the case: the parents of known siblings, not known
    if (!entity) return [box.id, { name: hide(box.name ?? ''), ghost: true }];
    // where somebody lives is a place on the wall, and says nothing more
    if (homes?.places.has(box.id)) return [box.id, { name: null, label: '', under: '', type: entity.type, letters: '', icon: null, family: 'place', path: null, picture: null, sure: entity.status !== 'suggested' }];
    const end = entity.type === 'organization' ? endOf(facts, box.id, day) : null;
    const told = box.name ?? wall.nameOf(box.id);
    const lead = spec.view === 'orbat' && !end && box.h >= TALL && spec.show?.level !== 'less' ? leaderOf(wall, box.id, names, hide) : null;
    const under = box.under && box.under !== lead?.label ? box.under : lead ? unitKind(entity.attrs?.arm, entity.attrs?.echelon) : box.under ?? (end ? `${end.words}${end.target ? ` ${wall.nameOf(end.target)}` : ''}` : box.kind === 'unit' ? unitKind(entity.attrs?.arm, entity.attrs?.echelon) : '');
    return [box.id, {
      name: !names && PRIVATE.has(entity.type) ? null : hide(told), label: entity.label, under: homes?.shared.has(box.id) ? '' : hide(under), type: entity.type,
      letters: isUnknown(entity) ? '?' : NAMED.has(entity.type) ? initials(entity.label) : '', icon: NAMED.has(entity.type) ? null : paths[entityIcon(entity)],
      family: entityFamily(entity.type) ?? 'actor', path: homes?.photos.has(box.id) ? null : entity.picture ?? null, picture: null,
      lead, side: sideOf(facts, spec, box.id, day), arm: entity.attrs?.arm ?? null, echelon: entity.attrs?.echelon ?? null,
      sure: entity.status !== 'suggested', gone: box.gone ?? Boolean(end), placed: entity.type === 'place' ? Boolean(entity.point) : undefined,
    }];
  }));
}

/** One picture of the case as data: cut to a small size, or blurred beyond recognition. */
export async function readPicture(src, { blurred = false } = {}) {
  const image = new Image();
  image.crossOrigin = 'anonymous';
  image.src = src;
  await image.decode();
  const [w, h] = [image.naturalWidth || image.width, image.naturalHeight || image.height];
  const scale = Math.min(1, EDGE / Math.max(w, h));
  const canvas = document.createElement('canvas');
  [canvas.width, canvas.height] = [Math.max(1, Math.round(w * scale)), Math.max(1, Math.round(h * scale))];
  const context = canvas.getContext('2d');
  context.fillStyle = '#ffffff';
  context.fillRect(0, 0, canvas.width, canvas.height);
  if (blurred) {
    // a handful of pixels is all that is kept: nothing can bring the face back from them
    const tiny = document.createElement('canvas');
    [tiny.width, tiny.height] = [Math.max(1, Math.round((w / Math.max(w, h)) * BLURRED)), Math.max(1, Math.round((h / Math.max(w, h)) * BLURRED))];
    tiny.getContext('2d').drawImage(image, 0, 0, tiny.width, tiny.height);
    context.imageSmoothingEnabled = true;
    context.drawImage(tiny, 0, 0, canvas.width, canvas.height);
  } else context.drawImage(image, 0, 0, canvas.width, canvas.height);
  return canvas.toDataURL('image/jpeg', 0.86);
}

/** The pictures the page needs, read at most a few at a time; one that will not read is left out. */
export async function readPictures(caseId, cards, { faces = true, read = readPicture, known = new Map() } = {}) {
  const wanted = [...cards.values()].flatMap((card) => [card, card.lead]).filter((card) => card?.path);
  await Promise.all(Array.from({ length: 6 }, async () => {
    for (let card = wanted.pop(); card; card = wanted.pop()) {
      const blurred = !faces && !CREST.has(card.type);
      const key = `${blurred ? 'blurred ' : ''}${card.path}`;
      if (!known.has(key)) known.set(key, await read(fileUrl(caseId, card.path), { blurred }).catch(() => null));
      card.picture = known.get(key);
    }
  }));
  return cards;
}

/** Whether a tie of the drawing reads the same from either end, so that it takes no arrow. */
const evenly = (facts) => (edge) => edge.kind === 'line' || Boolean(STATES[tieOf(facts, 'statement', edge.id)?.states ?? tieOf(facts, 'link', edge.id)?.states]?.both);

/** The room a whole drawing takes: its cards, and the ties of People that go round one, with their words. */
export function wholeOf({ box, edges }) {
  let [left, top, right, bottom] = [box.x, box.y, box.x + box.w, box.y + box.h];
  const hold = (x, y, aside = 0, over = 0) => {
    [left, right] = [Math.min(left, x - aside), Math.max(right, x + aside)];
    [top, bottom] = [Math.min(top, y - over), Math.max(bottom, y + over)];
  };
  for (const { path, label, lx, ly } of edges) {
    const [px, py, cx, cy, qx, qy] = path?.includes('Q') ? path.match(/-?\d+(?:\.\d+)?/g).map(Number) : [];
    if (qy === undefined) continue;
    for (const t of [0.25, 0.5, 0.75]) hold((1 - t) ** 2 * px + 2 * t * (1 - t) * cx + t * t * qx, (1 - t) ** 2 * py + 2 * t * (1 - t) * cy + t * t * qy, 4, 4);
    if (label) hold(lx, ly, Math.min(100, label.length * 3 + 24), 14);
  }
  return { x: left, y: top, w: right - left, h: bottom - top };
}

/** The part of the wall that is on screen, no wider than what is drawn there; null when nothing is. */
export function onScreen(drawing, visible) {
  if (!visible || !drawing?.box) return null;
  const whole = wholeOf(drawing);
  const [x, y] = [Math.max(visible.x, whole.x), Math.max(visible.y, whole.y)];
  const [w, h] = [Math.min(visible.x + visible.w, whole.x + whole.w) - x, Math.min(visible.y + visible.h, whole.y + whole.h) - y];
  const region = { x, y, w, h };
  return w > 0 && h > 0 && drawing.cards.some((card) => touches(card, region)) ? region : null;
}

/**
 * The page of a wall: `{ svg, width, height, title, filename }`. `region` is the part to draw, all of it
 * without. `names`, `homes` and `faces` false hide them. `known` keeps the pictures read between two calls.
 */
export async function wallPicture({ wall, drawing, region = null, theme = 'dark', names = true, homes = true, faces = true, title = wall.state.title, read, known }) {
  const { scene, spec, caseId } = wall.state;
  // who lives where is read of all the case says, a home that has no card included: a note may name it
  const all = wall.known ?? wall.facts;
  const lived = homes ? null : homesOf(all);
  const unnamed = names ? (text) => text : hider(Object.values(scene.entities).filter((entity) => PRIVATE.has(entity.type)));
  const unplaced = lived ? homeHider([...lived.places].map((id) => all.scene.entities[id]).filter(Boolean)) : (text) => text;
  const hide = (text) => unnamed(unplaced(text));
  const cards = await readPictures(caseId, cardsOfDrawing(wall, drawing, { names, homes: lived, hide }), { faces, read, known });
  const whole = { ...drawing, box: drawing.box && wholeOf(drawing) };
  const told = names && homes ? whole : {
    ...whole,
    zones: drawing.zones.map((zone) => ({ ...zone, title: hide(zone.title), under: hide(zone.under) })),
    edges: drawing.edges.map((edge) => ({ ...edge, label: lived?.ties.has(edge.id) ? '' : hide(edge.label) })),
  };
  const said = hide(title?.trim() || 'Wall');
  const day = dayText(wall.day);
  const kept = [!names && 'names', !homes && 'homes', !faces && 'faces'].filter(Boolean);
  const hidden = kept.length ? `${kept.join(', ').replace(/, (\w+)$/, ' and $1').replace(/^./, (first) => first.toUpperCase())} hidden` : '';
  // two readings of a wall, or a page to publish and one to keep, never write over each other
  const tail = [spec.view === 'people' ? '' : VIEWS[spec.view], day, hidden].filter(Boolean).join(' ');
  const named = [...(said.replaceAll(HIDDEN, '').trim() || 'Wall')].slice(0, MAX_SLUG - tail.length - 1).join('').trim();
  const page = wallPage({
    drawing: told, region, cards, theme, title: said, both: evenly(wall.facts), forces: spec.view === 'orbat',
    lines: [`${VIEWS[spec.view] ?? 'Wall'}, on ${day}`, hidden],
  });
  return { ...page, title: said, filename: slugify(`${named} ${tail}`, 'Wall') };
}

/** The small picture the list of walls shows, a PNG the case keeps smaller, or null when there is nothing to draw. */
export async function wallThumb({ wall, drawing, theme = 'dark', width = 480, height = 300 }) {
  if (!drawing?.cards?.length || !drawing.box) return null;
  const cards = await readPictures(wall.state.caseId, cardsOfDrawing(wall, drawing));
  // the picture's own shape, the wall in its middle
  const whole = wholeOf(drawing);
  const scale = Math.max(whole.w / width, whole.h / height);
  const [w, h] = [width * scale, height * scale];
  const region = { x: whole.x - (w - whole.w) / 2, y: whole.y - (h - whole.h) / 2, w, h };
  const { svg } = wallPage({ drawing, region, cards, theme, bare: true, both: evenly(wall.facts), forces: wall.state.spec.view === 'orbat' });
  const image = new Image();
  image.src = `data:image/svg+xml;charset=utf-8,${encodeURIComponent(svg)}`;
  await image.decode();
  const canvas = document.createElement('canvas');
  [canvas.width, canvas.height] = [width, height];
  canvas.getContext('2d').drawImage(image, 0, 0, width, height);
  return new Promise((resolve) => canvas.toBlob(resolve, 'image/png'));
}
