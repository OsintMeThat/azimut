/**
 * The wall as a picture: what goes on the page, the faces read and blurred, the file.
 *
 * The drawing is the canvas's own (`drawing()`), written out by `pictureDraw.js`. What is hidden
 * is hidden in the file: a face is blurred in its pixels before it is written, and a name or a
 * home is not written at all, neither on its card nor in the words of another. What counts as one
 * is the server's to say (`engine/wallhidden.py`), of all the case, as for a wall sent as a file.
 */
import { paths } from '../../components/Icon.svelte';
import { api } from '../api.js';
import { MAX_SLUG, slugify } from '../naming.js';
import { entityIcon } from '../entityIcon.js';
import { entityFamily } from '../entityTypes.svelte.js';
import { fileUrl } from '../fileUrl.js';
import { dayText, endOf, sideOf, tieOf } from './cardFacts.js';
import { heldAt, STATES } from './day.js';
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

/**
 * What `written` says with the names of people or their homes hidden: `written(hide, held)` writes
 * the page's words through `hide`, and draws nothing of what is in `held`. It is called once for the
 * words it has, which the case answers covered, then with those: a word it did not have stays hidden.
 */
async function hiding(written, { caseId, cards, names, homes, ask }) {
  const words = new Set();
  written((text) => { if (text) words.add(String(text)); return text; }, null);
  const said = [...words];
  const answer = await ask(`/api/cases/${encodeURIComponent(caseId)}/walls/hide`, { names, homes, cards, words: said });
  const covered = new Map(said.map((text, at) => [text, answer.words[at]]));
  const [places, ties, shared, photos] = ['places', 'ties', 'shared', 'photos'].map((key) => new Set(answer[key]));
  return written((text) => (text ? covered.get(String(text)) ?? HIDDEN : text), { places, ties, shared, photos });
}

/** A name where nothing of it is hidden, else nothing: its letters and the tint made from it tell it too. */
const openly = (name, hide) => (hide(name) === name ? name : '');

/** Under this height a unit's card has no room for who leads it, on screen as here. */
const TALL = 80;
/** Who leads a unit that day. */
const leaderAt = ({ facts, day, state }, id) => state.scene.entities[heldAt(facts, 'led-by', id, day)?.target] ?? null;
/** Them as the unit's card shows them: `{ name, role, type, path, picture }`. */
const asLeader = (leader, names, hide, homes) => ({
  name: names ? hide(leader.label) : null, role: hide(leader.attrs?.role ?? ''),
  type: leader.type, path: homes?.photos.has(leader.id) ? null : leader.picture ?? null, picture: null,
});

/** What each card of the drawing says: `Map(id → …)`, as `pictureDraw.wallPage` reads it. `homes` is what of it would show one. */
export function cardsOfDrawing(wall, drawing, { names = true, homes = null, hide = (text) => text } = {}) {
  const { facts, day } = wall;
  const { scene, spec } = wall.state;
  const free = new Map([...(spec.people?.free ?? []), ...[spec.orbat, spec.family].flatMap((part) => part?.notes ?? []).map((note) => ({ ...note, kind: 'note' }))].map((card) => [card.id, card]));
  return new Map(drawing.cards.map((box) => {
    const own = free.get(box.id);
    if (own) return [box.id, { free: own.kind, name: hide(own.text), state: own.state }];
    const entity = scene.entities[box.id];
    // a label the canvas draws for nobody of the case: the parents of known siblings, not known
    if (!entity) return [box.id, { name: hide(box.name ?? ''), ghost: true }];
    // where somebody lives is a place on the wall, and says nothing more
    if (homes?.places.has(box.id)) return [box.id, { name: null, label: '', under: '', type: entity.type, letters: '', icon: null, family: entityFamily(entity.type) ?? 'place', path: null, picture: null, sure: entity.status !== 'suggested' }];
    const end = entity.type === 'organization' ? endOf(facts, box.id, day) : null;
    const told = box.name ?? wall.nameOf(box.id);
    const leader = spec.view === 'orbat' && !end && box.h >= TALL && spec.show?.level !== 'less' ? leaderAt(wall, box.id) : null;
    const covered = !names && PRIVATE.has(entity.type);
    const label = covered ? '' : openly(entity.label, hide);
    const under = box.under && box.under !== leader?.label ? box.under : leader ? unitKind(entity.attrs?.arm, entity.attrs?.echelon) : box.under ?? (end ? `${end.words}${end.target ? ` ${wall.nameOf(end.target)}` : ''}` : box.kind === 'unit' ? unitKind(entity.attrs?.arm, entity.attrs?.echelon) : '');
    return [box.id, {
      name: covered ? null : hide(told), label, under: homes?.shared.has(box.id) ? '' : hide(under), type: entity.type,
      letters: isUnknown(entity) ? '?' : NAMED.has(entity.type) ? initials(label) : '', icon: NAMED.has(entity.type) ? null : paths[entityIcon(entity)],
      family: entityFamily(entity.type) ?? 'actor', path: homes?.photos.has(box.id) ? null : entity.picture ?? null, picture: null,
      lead: leader && asLeader(leader, names, hide, homes), side: sideOf(facts, spec, box.id, day), arm: entity.attrs?.arm ?? null, echelon: entity.attrs?.echelon ?? null,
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

/** The forces with what their crest is read from, for `readPictures` to give each its `picture`. */
const crested = (zones, entities) => zones.map((zone) => ({ ...zone, type: 'organization', path: entities[zone.id]?.picture ?? null, picture: null }));
const withCrests = (cards, zones) => new Map([...cards, ...zones.map((zone) => [`zone ${zone.id}`, zone])]);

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
export async function wallPicture({ wall, drawing, region = null, theme = 'dark', names = true, homes = true, faces = true, title = wall.state.title, read, known, ask = api.post }) {
  const { scene, spec, caseId } = wall.state;
  // all that is read of the wall is read now: by the time its pictures are, another may be open
  const [day, both] = [dayText(wall.day), evenly(wall.facts)];
  const written = (hide, held) => ({
    cards: cardsOfDrawing(wall, drawing, { names, homes: held, hide }),
    zones: crested(drawing.zones, scene.entities).map((zone) => ({ ...zone, title: hide(zone.title), under: hide(zone.under) })),
    edges: drawing.edges.map((edge) => ({ ...edge, label: held?.ties.has(edge.id) ? '' : hide(edge.label) })),
    said: hide(title?.trim() || 'Wall'),
  });
  const { cards, zones, edges, said } = names && homes ? written((text) => text, null)
    : await hiding(written, { caseId, cards: Object.keys(scene.entities), names: !names, homes: !homes, ask });
  await readPictures(caseId, withCrests(cards, zones), { faces, read, known });
  const told = { ...drawing, box: drawing.box && wholeOf(drawing), zones, edges };
  const kept = [!names && 'names', !homes && 'homes', !faces && 'faces'].filter(Boolean);
  const hidden = kept.length ? `${kept.join(', ').replace(/, (\w+)$/, ' and $1').replace(/^./, (first) => first.toUpperCase())} hidden` : '';
  // two readings of a wall, or a page to publish and one to keep, never write over each other
  const tail = [spec.view === 'people' ? '' : VIEWS[spec.view], day, hidden].filter(Boolean).join(' ');
  const named = [...(said.replaceAll(HIDDEN, '').trim() || 'Wall')].slice(0, MAX_SLUG - tail.length - 1).join('').trim();
  const page = wallPage({
    drawing: told, region, cards, theme, title: said, both, forces: spec.view === 'orbat',
    lines: [`${VIEWS[spec.view] ?? 'Wall'}, on ${day}`, hidden],
  });
  return { ...page, title: said, filename: slugify(`${named} ${tail}`, 'Wall') };
}

/** The small picture the list of walls shows, a PNG the case keeps smaller, or null when there is nothing to draw. */
export async function wallThumb({ wall, drawing, theme = 'dark', width = 480, height = 300 }) {
  if (!drawing?.cards?.length || !drawing.box) return null;
  const [both, forces] = [evenly(wall.facts), wall.state.spec.view === 'orbat'];
  const [cards, zones] = [cardsOfDrawing(wall, drawing), crested(drawing.zones, wall.state.scene.entities)];
  await readPictures(wall.state.caseId, withCrests(cards, zones));
  // the picture's own shape, the wall in its middle
  const whole = wholeOf(drawing);
  const scale = Math.max(whole.w / width, whole.h / height);
  const [w, h] = [width * scale, height * scale];
  const region = { x: whole.x - (w - whole.w) / 2, y: whole.y - (h - whole.h) / 2, w, h };
  const { svg } = wallPage({ drawing: { ...drawing, zones }, region, cards, theme, bare: true, both, forces });
  const image = new Image();
  image.src = `data:image/svg+xml;charset=utf-8,${encodeURIComponent(svg)}`;
  await image.decode();
  const canvas = document.createElement('canvas');
  [canvas.width, canvas.height] = [width, height];
  canvas.getContext('2d').drawImage(image, 0, 0, width, height);
  return new Promise((resolve) => canvas.toBlob(resolve, 'image/png'));
}
