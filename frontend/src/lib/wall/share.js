/**
 * What a wall is sent as, and how a file brought in is read: the lines the server compared it
 * into (`engine/wallexchange_compare.py`), sorted, decided, and put on a wall.
 */
import { api } from '../api.js';
import { dismissToast, toast } from '../state.svelte.js';
import { LEVELS, whenText } from './cardFacts.js';
import { dayOf } from './day.js';
import { isPlaced } from './peopleCards.js';
import { laidOut } from './peopleStart.js';

/** `needs` says what the wall must hold for the format to say anything. */
export const FORMATS = Object.freeze([
  { id: 'wall', icon: 'wall', label: 'Azimut wall', hint: 'Another Azimut opens it, with its ties, dates and sources' },
  { id: 'units', icon: 'shield', label: 'Units', hint: 'A table for a spreadsheet, one line per unit', needs: 'organization' },
  { id: 'ties', icon: 'table', label: 'People and ties', hint: 'A table for a spreadsheet, one line per tie' },
  { id: 'gedcom', icon: 'tree', label: 'GEDCOM', hint: 'For family tree programs', needs: 'person', other: true },
  { id: 'ftm', icon: 'graph', label: 'FollowTheMoney', hint: 'For Aleph and other investigation tools', other: true },
]);

/** What a sender may keep back, with what is said of each. A file that has left cannot be
 * called back, so all but the sources stay home until they are let out. `cites` says what a
 * statement of the wall must rest on for the question to come up. */
export const KEEPS = Object.freeze([
  { id: 'identifiers', label: 'Phones, plates and accounts', hint: 'Emails and ship or aircraft numbers too, and any quote or photo that gives one' },
  { id: 'homes', label: 'Homes', hint: 'Where somebody lives, its photos, and who was seen there' },
  { id: 'notes', label: 'Private notes', hint: 'Notes of the people and units, and the notes, lines and names of groups on the wall' },
  { id: 'births', label: 'Birth dates of the living', hint: 'Of whoever has no date of death here' },
  { id: 'witnesses', label: 'Names of witnesses', hint: 'Whoever told a statement is “Witness 1”, and a quote that names them stays', cites: 'person' },
  { id: 'sources', label: 'Names of the sources', hint: 'Also their addresses, their quotes and how each was worked out' },
]);

/** The switches worth showing. `heard`: whether the case cites somebody, whose name a title may hold
 * though nothing on this wall rests on them. */
export const keepsFor = (scene, heard = false) => KEEPS.filter((one) => !one.cites || heard || Object.values(scene?.sources ?? {}).some((source) => source.type === one.cites));

/** What no hiding finds, said wherever something can be hidden. */
export const NOT_FOUND = 'A name or an address written on a photo, spelled another way or with another ending, is not found.';

export const keptAtFirst = () => Object.fromEntries(KEEPS.map(({ id }) => [id, id !== 'sources']));

export const formatsFor = (scene) => {
  const held = new Set(Object.values(scene?.entities ?? {}).map((entity) => entity.type));
  return FORMATS.filter((format) => !format.needs || held.has(format.needs));
};

export function sizeText(bytes) {
  if (bytes < 1024) return `${bytes} B`;
  return bytes < 1024 * 1024 ? `${Math.round(bytes / 1024)} KB` : `${(bytes / 1024 / 1024).toFixed(1)} MB`;
}

/** What a preview says of the answers it closed: the case knows a newer one, which stays home. */
export const endsText = (count) => (count === 1 ? 'An end given for 1 answer the case knows has changed' : `Ends given for ${count} answers the case knows have changed`);

/** What stays home, in one line under a table. */
export const leftText = (left) => left.map(({ what, count }) => (count > 1 ? `${what} (${count})` : what)).join(', ');

// -- the lines of a comparison -------------------------------------------------------------

/** What the analyst answered for a line, or what is offered. */
export const answerOf = (line, choices) => choices[line.id] ?? line.pick;

/** The lines in the order they are read: what to decide first, then what is new. */
export function sections(lines) {
  const out = { unsure: [], clash: [], fresh: [], more: [], same: [] };
  for (const line of lines) {
    if (line.unsure) out.unsure.push(line);
    else if (line.state === 'clash') out.clash.push(line);
    else if (line.state === 'new') out.fresh.push(line);
    else if (line.kind === 'thing' && line.adds && Object.keys(line.adds).length) out.more.push(line);
    else out.same.push(line);
  }
  return out;
}

/** How many answers are still missing. A disagreement about somebody left out needs none. */
export const undecided = (lines, choices) => lines.filter((line) => line.unsure || (line.state === 'clash' && !choices[line.id])).length;

/** How many lines would be written. */
export const kept = (lines, choices) => {
  const out = leftOut(lines, choices);
  return lines.filter((line) => ['add', 'theirs', 'both'].includes(answerOf(line, choices)) && !missing(line, out)).length;
};

/** The new things the analyst leaves out: `{ id: name }`. */
export const leftOut = (lines, choices) => Object.fromEntries(
  lines.filter((line) => line.kind === 'thing' && line.state === 'new' && answerOf(line, choices) === 'leave').map((line) => [line.thing, line.title]),
);

/** Whoever a tie needs that is left out, by name; '' when nobody is. */
export const missing = (line, out) => line.needs.map((id) => out[id]).filter(Boolean).join(' and ');

/** What backs one side of a line: its date, how sure, its sources. */
export function factWords(side) {
  if (!side) return '';
  const sources = side.sources.slice(0, 2).join(', ') + (side.sources.length > 2 ? ` and ${side.sources.length - 2} more` : '');
  return [whenText(side.when), LEVELS.find((level) => level.word === side.confidence)?.label, sources].filter(Boolean).join(' · ');
}

/** What the server is told: how to read the file, the matches made by hand, the answers. */
export function asked({ reading, matches, choices, digest, sender }) {
  return JSON.stringify({ ...reading, matches, ...(sender ? { sender } : {}), ...(digest ? { digest, choices } : {}) });
}

export function sending(file, body) {
  const form = new FormData();
  form.append('file', file, file.name);
  form.append('asked', body);
  return form;
}

/** A pasted list (`linesIn`'s lines) as a file, to be compared like any other. `family`: read on a
 * family, where somebody under somebody is their child (`engine/wallexchange_list.py`). */
export const listFile = (lines, family = false) => new File([JSON.stringify({ format: 'azimut-list', family, lines })], 'Pasted list', { type: 'application/json' });

// -- onto a wall -----------------------------------------------------------------------------

/** Between what stood on the wall and what a file puts beside it. */
const AIR = 260;
const CARD = { w: 190, h: 90 };

const spots = (people) => [...Object.values(people.cards), ...people.free].filter(isPlaced);

/** Add what a file brought to a layout. What the wall already arranges stays where it is. */
export function putOn(spec, layout) {
  const { people, orbat, family } = spec;
  const mine = spots(people);
  const theirs = spots(layout);
  let dx = 0;
  let dy = 0;
  if (mine.length && theirs.length) {
    dx = Math.max(...mine.map((at) => at.x)) + CARD.w + AIR - Math.min(...theirs.map((at) => at.x));
    dy = Math.min(...mine.map((at) => at.y)) - Math.min(...theirs.map((at) => at.y));
  }
  // one with no place yet gets it once it is on this wall
  const beside = (at) => (isPlaced(at) ? { ...at, x: at.x + dx, y: at.y + dy } : at);
  for (const [id, at] of Object.entries(layout.cards)) people.cards[id] ??= beside(at);
  for (const card of layout.free) people.free.push(beside(card));
  people.lines.push(...layout.lines);
  people.groups.push(...layout.groups);
  const add = (list, ids) => { for (const id of ids) if (!list.includes(id)) list.push(id); };
  add(orbat.roots, layout.roots.filter((id) => !orbat.loose.includes(id)));
  add(orbat.loose, layout.loose.filter((id) => !orbat.roots.includes(id)));
  add(family.roots, layout.family);
  orbat.notes.push(...layout.pinned);
  family.notes.push(...layout.beside);
  for (const key of ['sides', 'folds', 'order']) for (const [id, value] of Object.entries(layout[key])) orbat[key][id] ??= value;
}

/** Say what runs when it takes a moment: hundreds of cards go out and come back in seconds. */
async function saying(words, go) {
  let shown = null;
  const wait = setTimeout(() => { shown = toast(words, 'info', 0); }, 400);
  try {
    return await go();
  } finally {
    clearTimeout(wait);
    if (shown !== null) dismissToast(shown);
  }
}

/** What its step of Undo is called. */
export const broughtIn = (name) => `Brought in ${name}`;

/** Bring the lines kept into the case, and onto the wall, as one step of Undo. `landed` is called
 * once the case holds them: what fails after that is only their place on the wall. */
export async function bringIn(wall, file, answers, name, landed = () => {}) {
  const { sender, reading, matches } = answers;
  return wall.together(broughtIn(name), async (wall) => {
    const brought = await wall.act(broughtIn(name), async (at) => {
      const done = await api.post(`${at.walls}/bring`, sending(file, asked(answers)));
      landed(done);
      let { receipt } = done;
      let back = null;
      return {
        value: done,
        undo: async () => {
          back = await saying(`Taking ${name} back out…`, () => api.post(`${at.walls}/bring/undo`, { receipt }));
          if (back.kept) toast('Taken back, but for what was changed here since.', 'warn');
        },
        redo: async () => {
          const body = { ...reading, matches, ...(sender ? { sender } : {}), receipt, trash: back?.trash ?? null, links: back?.links ?? [] };
          ({ receipt } = await saying(`Bringing ${name} in again…`, () => api.post(`${at.walls}/bring/redo`, sending(file, JSON.stringify(body)))));
        },
      };
    });
    const { layout } = brought;
    const spare = layout.place.filter((id) => !wall.state.spec.people.cards[id]);
    if (spare.length) {
      // laid out by their ties, as a wall started from the case is
      const scene = await api.post(`/api/cases/${encodeURIComponent(wall.state.caseId)}/walls/scene`, { members: spare, roots: [], family: [] });
      layout.cards = { ...laidOut(spare, scene, wall.day ?? dayOf(layout.day)).people.cards, ...layout.cards };
    }
    await wall.edit('Placed what was brought in', (spec) => {
      const bare = !spots(spec.people).length && !spec.orbat.roots.length && !spec.orbat.loose.length && !spec.family.roots.length;
      putOn(spec, layout);
      spec.view = layout.view;
      if (bare) spec.day ??= layout.day;
    });
    return brought;
  });
}

