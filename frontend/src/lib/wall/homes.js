/**
 * Where somebody lives, taken out of a picture of the wall: which places are homes, the ties that
 * say so, and the words and positions that would give one away. The same rule as a wall sent as a
 * file (`engine/wallexchange_keep.py`).
 */
import { kmBetween } from './apart.js';
import { STATES } from './day.js';

const HIDDEN = '•••';
/** A place of one of these kinds is one, whoever lives there. */
const LIVED_IN = new Set(['home', 'house', 'flat', 'apartment', 'residence']);
/** The other words of a tie to a place: somewhere they work, a site of theirs. */
const ELSEWHERE = new Set(['work', 'site']);
/** What a photo shows: one tied so to a home shows it. */
const SHOWS = new Set(['appears-in', 'located-at', 'depicts']);
/** How near two points are one place, in km, and how near one a written position gives it away. */
const NEAR = 0.06;
const WRITTEN = 1.2;
const POSITION = /(-?\d{1,2}\.\d{2,})(\s*[°NS]*\s*[,;/ ]\s*)(-?\d{1,3}\.\d{2,})/g;

const pointOf = (entity) => entity?.point ?? null;
const words = (text) => String(text ?? '').toLowerCase().split(/[^\p{L}]+/u);

/**
 * `{ places, ties, shared, photos }`, sets of ids, read of all the case says of what is on the wall
 * (`wall.known`). `shared` are the bases somebody also lives at, which stay on the page without that.
 */
export function homesOf(facts) {
  const { entities = {}, links = [], statements = [] } = facts.scene ?? {};
  const all = Object.entries(entities);
  const places = new Set(all.filter(([, one]) => one.type === 'place' && words(one.attrs?.kind).some((word) => LIVED_IN.has(word))).map(([id]) => id));
  const { link: based, target } = STATES['based-at'];
  const at = [
    ...links.filter((row) => row.type === based).map((row) => ({ id: row.id, who: row.from, place: row.to, word: row.nature })),
    ...statements.filter((row) => row.states === 'based-at').map((row) => ({ id: row.id, who: row.about, place: row[target], word: row.value })),
  ];
  const barracks = new Set(at.filter(({ who }) => entities[who]?.type === 'organization').map(({ place }) => place));
  const ties = new Set();
  const shared = new Set();
  for (const { id, who, place, word } of at) {
    if (word !== 'home' && (entities[who]?.type !== 'person' || ELSEWHERE.has(word))) continue;
    ties.add(id);
    // a base others share is theirs too: with no word saying it is a home, only the tie is kept back
    if (place) (word === 'home' || !barracks.has(place) ? places : shared).add(place);
  }
  // another card of the same address is that address
  for (const row of links) if (row.type === 'same-site-as' && (places.has(row.from) || places.has(row.to))) places.add(row.from).add(row.to);
  const known = [...places].map((id) => pointOf(entities[id])).filter(Boolean);
  for (const [id, one] of all) if (one.type === 'place' && pointOf(one) && known.some((point) => kmBetween(point, one.point) <= NEAR)) places.add(id);
  const photos = new Set(links.filter((row) => SHOWS.has(row.type)).flatMap((row) => (places.has(row.to) ? [row.from] : places.has(row.from) ? [row.to] : [])));
  return { places, ties, shared, photos };
}

/** Takes the homes out of any words: their names, the numbered part of an address, a position beside one. */
export function homeHider(entities) {
  const said = new Set();
  for (const { label, attrs } of entities) {
    for (const name of [label, ...String(attrs?.aliases ?? '').split(/[;\n]/), attrs?.address]) {
      const whole = String(name ?? '').trim();
      if (whole.length > 3 && !LIVED_IN.has(whole.toLowerCase())) said.add(whole);
      for (const piece of whole.split(',').map((part) => part.trim())) if (/\d/.test(piece) && piece.length > 4 && /\s/.test(piece)) said.add(piece);
    }
  }
  const points = entities.map(pointOf).filter(Boolean);
  const escaped = [...said].sort((a, b) => b.length - a.length).map((one) => one.replace(/[.*+?^${}()|[\]\\]/g, '\\$&').replace(/\s+/g, '\\s+'));
  const any = escaped.length ? new RegExp(`(?<![\\p{L}\\p{N}])(?:${escaped.join('|')})(?![\\p{L}\\p{N}])`, 'giu') : null;
  return (text) => {
    if (!text) return text;
    const named = any ? String(text).replace(any, HIDDEN) : String(text);
    return points.length ? named.replace(POSITION, (all, lat, between, lon) => (points.some((point) => kmBetween(point, { lat: Number(lat), lon: Number(lon) }) <= WRITTEN) ? HIDDEN : all)) : named;
  };
}
