/**
 * What the bar of days shows: every dated change of the reading on screen, in words, where each
 * falls on the bar, and the years or months written under it.
 *
 * Only what a reading draws counts: the units under its forces, the cards of the free wall, the
 * people of a family with their births and deaths. A wall with nothing dated has no change, and
 * then no bar.
 */
import { heldAt, historyOf, isoOf, nameAt, STATES, turnsOf } from './day.js';
import { formatTemporalValue } from '../timeline.js';
import { dayText, isCoarse } from './cardFacts.js';
import { readKin } from './family.js';
import { rangeOf } from './familyTree.js';
import { readTree } from './orbatTree.js';
import { familyShown, forcesShown } from './seeds.js';
import { sentence } from './words.js';

/** What a tie's end says, when nothing takes its place. */
const OVER = {
  'part-of': (who, target) => `${who} is no longer part of ${target}`,
  'led-by': (who, target) => `${target} no longer leads ${who}`,
  'based-at': (who, target) => `${who} has left ${target}`,
  named: (who, target) => `${who} is no longer called ${target}`,
  ended: (who) => `${who} is back`,
  'member-of': (who, target) => `${who} has left ${target}`,
  'partner-of': (who, target) => `${who} and ${target} are no longer together`,
  'associated-with': (who, target) => `${who} is no longer tied to ${target}`,
  owns: (who, target) => `${who} no longer owns ${target}`,
  uses: (who, target) => `${who} no longer uses ${target}`,
};
const LOST = new Set(['destroyed', 'damaged', 'abandoned']);

/** Every unit ever under the forces the wall shows, those included. */
function unitsOf(facts, spec) {
  const { under } = readTree(facts);
  const { roots, loose } = forcesShown(facts, spec);
  const out = new Set();
  const next = [...roots, ...loose];
  while (next.length) {
    const id = next.pop();
    if (out.has(id)) continue;
    out.add(id);
    for (const { unit } of under.get(id) ?? []) next.push(unit);
  }
  return out;
}

/** Whose cards a reading shows: those put by hand, the forces with all that was ever under them, or the family. */
export function shownIn(facts, spec, view = spec.view) {
  if (view === 'family') return readKin(facts, familyShown(facts, spec).roots).people;
  return view === 'orbat' ? unitsOf(facts, spec) : new Set(Object.keys(spec.people.cards));
}

const KIN = new Set(['parent-of', 'partner-of']);
/** Whose changes a reading shows: `{ about(turn), people }`, `people` those whose births it tells. */
function scopeOf(facts, spec, view) {
  const cards = shownIn(facts, spec, view);
  if (view === 'family') return { people: cards, about: ({ states, subject, target }) => KIN.has(states) && cards.has(subject) && cards.has(target) };
  if (view === 'orbat') return { people: new Set(), about: ({ subject }) => cards.has(subject) };
  return { people: new Set(), about: ({ subject, target }) => cards.has(subject) && (target === null || cards.has(target) || !facts.scene.entities[target]) };
}

/** When a change happened, as closely as the case knows: `{ on, loose }`, "14 Mar 2026", or "Mar 2026" and "2012", `loose`. */
function onWords(raw, day, ends = false) {
  const parts = String(raw ?? '').split('/');
  const own = ends ? parts.at(-1) : parts[0];
  const about = /[~?%]/.test(own);
  if (!isCoarse(own)) return { on: `${about ? 'about ' : ''}${dayText(day)}`, loose: about };
  return { on: `${ends ? 'after ' : about ? 'about ' : ''}${formatTemporalValue(own.replace(/[~?%]/g, '')).label}`, loose: true };
}

/**
 * Every dated change of a reading, the first first: `[{ day, on, loose, kind, subject, statement, text }]`.
 * `kind` is 'tie', 'loss', 'count', 'seen', 'birth' or 'death'. What a tie's end gives way to is
 * said rather than the end: "3rd Battalion is part of 12th Brigade" again.
 */
export function changesOf(facts, spec, view) {
  const { people, about } = scopeOf(facts, spec, view);
  const { entities } = facts.scene;
  const out = [];
  const seen = new Set();
  const add = (change) => {
    const key = `${change.day} ${change.text}`;
    if (!seen.has(key)) out.push(change);
    seen.add(key);
  };
  const turns = turnsOf(facts).filter(about);
  const begins = new Set(turns.filter((turn) => !turn.ends).map((turn) => `${turn.day} ${turn.states} ${turn.subject}`));
  for (const { day, ends, states, subject, target, statement } of turns) {
    const claim = facts.claims.get(statement);
    const name = (id) => (STATES[states].target === 'value' ? id : id ? nameAt(facts, id, day) || entities[id]?.label || '' : '');
    const who = nameAt(facts, subject, ends || states !== 'named' ? day : day - 1);
    const change = { day, ...onWords(claim.when?.raw, day, ends), subject, statement, kind: states === 'equipped-with' ? (LOST.has(claim.condition) ? 'loss' : 'count') : states === 'seen-at' ? 'seen' : 'tie' };
    if (!ends) {
      add({ ...change, text: sentence(states, who, name(target), claim) });
      continue;
    }
    if (states === 'equipped-with' || (STATES[states].one && begins.has(`${day} ${states} ${subject}`))) continue;
    const next = STATES[states].one ? heldAt(facts, states, subject, day) : null;
    if (next?.target && next.target !== target && name(next.target)) add({ ...change, text: sentence(states, who, name(next.target), { value: next.value }) });
    else if (OVER[states] && next?.target !== target) add({ ...change, text: OVER[states](who, name(target)) });
  }
  // somebody with no card took the place of one who has: what was drawn is over, and that is all it says
  const elsewhere = (facts.scene.beyond?.statements ?? []).filter((claim) => STATES[claim.states]?.one && STATES[claim.states].target !== 'value' && entities[claim.about]);
  for (const key of new Set(elsewhere.map((claim) => `${claim.states} ${claim.about}`))) {
    const [states, subject] = key.split(' ');
    historyOf(facts, states, subject).forEach((span, i, spans) => {
      if (!span.target || entities[span.target] || !facts.claims.get(span.statement)?.when) return;
      const was = spans[i - 1]?.target ?? null;
      const ended = states === 'ended';
      if (!(ended || entities[was]) || !about({ states, subject, target: ended ? null : was })) return;
      const who = nameAt(facts, subject, span.from);
      add({ day: span.from, ...onWords(facts.claims.get(span.statement).when.raw, span.from), kind: 'tie', subject, statement: spans[i - 1]?.statement ?? null,
        text: ended ? sentence(states, who, 'another') : OVER[states](who, nameAt(facts, was, span.from)) });
    });
  }
  for (const id of people) {
    const { label = '', attrs } = entities[id] ?? {};
    const [born, died] = [rangeOf(attrs?.born), rangeOf(attrs?.died)];
    if (born) add({ day: born.from, ...onWords(attrs.born, born.from), kind: 'birth', subject: id, statement: null, text: `${label} is born` });
    if (died) add({ day: died.to, ...onWords(attrs.died, died.to), kind: 'death', subject: id, statement: null, text: `${label} dies` });
  }
  return out.sort((a, b) => a.day - b.day);
}

/** The days a hand steps through: every change, the counting of equipment left out unless it is all there is. */
export function stepsOf(changes) {
  const told = changes.filter(({ kind }) => kind !== 'loss' && kind !== 'count' && kind !== 'seen');
  return [...new Set((told.length ? told : changes).map(({ day }) => day))];
}

/**
 * The days the bar covers, a little air at both ends: `{ from, to, last }`. It reaches today when
 * the last change is near enough; `last` is the day its right end stands for, null for today.
 */
export function spanOf(changes, today) {
  const [first, last] = [changes[0].day, changes.at(-1).day];
  const pad = Math.max(7, Math.round((last - first) * 0.04));
  const near = today - last <= Math.max(90, (last - first) * 0.6);
  return { from: Math.min(first - pad, today), to: near ? Math.max(today, last + pad) : last + pad };
}

/** Marks a hand can press, those too near each other as one: `[{ x, day, changes }]`, `x` from 0 to `width`. */
export function marksOf(changes, { from, to }, width, gap = 16) {
  const at = (day) => ((day - from) / (to - from)) * width;
  const out = [];
  for (const change of changes) {
    const x = at(change.day);
    const last = out.at(-1);
    if (last && x - last.start < gap) last.changes.push(change);
    else out.push({ start: x, changes: [change] });
  }
  return out.map(({ start, changes: own }) => ({ x: (start + at(own.at(-1).day)) / 2, day: own[0].day, changes: own }));
}

const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
const utc = (year, month, day = 1) => Math.round(Date.UTC(year, month, day) / 86400000);

/** What is written under the bar, as close as it reads: `[{ day, label, strong }]`, `strong` for a year among months. */
export function ticksOf({ from, to }, width, least = 58) {
  const perDay = width / (to - from);
  const start = new Date(from * 86400000);
  const [year, month] = [start.getUTCFullYear(), start.getUTCMonth()];
  const out = [];
  const put = (day, label, strong = false) => { if (day >= from && day <= to) out.push({ day, label, strong }); };
  const days = [1, 2, 7].find((step) => step * perDay >= least);
  if (days) {
    for (let day = from; day <= to; day += days) {
      const at = new Date(day * 86400000);
      put(day, `${at.getUTCDate()} ${MONTHS[at.getUTCMonth()]}`);
    }
    return out;
  }
  const months = [1, 2, 3, 6].find((step) => step * 30 * perDay >= least);
  if (months) {
    for (let i = month - (month % months); utc(year, i) <= to; i += months) {
      const at = new Date(Date.UTC(year, i));
      put(utc(year, i), at.getUTCMonth() ? MONTHS[at.getUTCMonth()] : String(at.getUTCFullYear()), !at.getUTCMonth());
    }
    return out;
  }
  const years = [1, 2, 5, 10, 20, 50, 100].find((step) => step * 365 * perDay >= least) ?? 200;
  for (let at = Math.ceil(year / years) * years; utc(at, 0) <= to; at += years) put(utc(at, 0), String(at));
  return out;
}

/** The change before a day and the one after it, of the days a hand steps through; null for none. */
export const around = (steps, day) => ({ before: steps.filter((step) => step < day).at(-1) ?? null, after: steps.find((step) => step > day) ?? null });
