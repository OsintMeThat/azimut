/**
 * A family as the case tells it: who is whose child, who was with whom, who is there on a day.
 *
 * `readFamily` finds everybody tied to the people a wall starts from, through parents, children
 * and partners, whatever their dates: the tree keeps one shape through the years, and a day only
 * says who is there yet. `readUnions` then puts the children under their parents.
 *
 * Nothing is supposed. One known parent stays one; two people with a child and no tie between
 * them are only the parents of the same child; and where two people are each said to be the
 * same parent, one is drawn so and the other as what is also said. Somebody the case only calls
 * a brother or a sister stands beside the other: under the parents of that one when they are
 * known, else under parents nobody knows (`ghost`), of which nothing is filed.
 */
import { dayOf, heldAll } from './day.js';
import { fold } from './echelon.js';

const pairOf = (a, b) => (a < b ? `${a} ${b}` : `${b} ${a}`);

/** The first and the last day a date may be, whatever is missing of it: "1951", "1951-03", "1951~". */
export function rangeOf(raw) {
  const ends = String(raw ?? '').split('/');
  const read = (part) => /^(\d{4})(?:-(\d{2}))?(?:-(\d{2}))?/.exec(part);
  const [first, last] = [read(ends[0]), read(ends.at(-1))];
  if (!first || !last) return null;
  const from = dayOf(`${first[1]}-${first[2] ?? '01'}-${first[3] ?? '01'}`);
  const to = last[3] ? dayOf(last[0]) : Math.round(Date.UTC(Number(last[1]), last[2] ? Number(last[2]) : 12, 0) / 86400000);
  return { from, to };
}
const born = (entity) => rangeOf(entity?.attrs?.born)?.from ?? null;
/** The day somebody is dead by: the end of the year when only the year is known. */
const died = (entity) => rangeOf(entity?.attrs?.died)?.to ?? null;

/** What a tie's own words call a brother or a sister, a half one included and one by marriage not. */
const SIBLINGS = new Set(`brother brothers sister sisters sibling siblings twin twins halfbrother halfsister
  frere freres soeur soeurs jumeau jumelle jumeaux demifrere demisoeur hermano hermana hermanos hermanas gemelo gemela
  bruder schwester geschwister zwilling halbbruder halbschwester fratello sorella fratelli gemello gemella irmao irma irmaos
  brat siostra broer zus tweeling брат сестра братья сестры близнец брати близнюк اخ اخت شقيق شقيقة شقيقه توام אח אחות`.split(/\s+/).map(fold));
const BY_MARRIAGE = /in[- ]law|beau|belle|cunad|schwag|schwieger|cognat|cunhad|step|stief|сводн/;
export function siblingWords(words) {
  const said = fold(words ?? '').replace(/œ/g, 'oe').replace(/half[- ]/g, 'half').replace(/demi[- ]/g, 'demi');
  return Boolean(said) && !BY_MARRIAGE.test(said) && said.split(/[^\p{L}]+/u).some((word) => SIBLINGS.has(word));
}
/** Who is a brother or a sister of whom by a tie's words alone: `Map(id → Set(id))`. */
function siblingsBy(facts) {
  const out = new Map();
  for (const map of [facts.base, facts.said]) {
    for (const [key, entries] of map) {
      if (!key.startsWith('associated-with ')) continue;
      const subject = key.slice('associated-with '.length);
      for (const { target, confidence, value } of entries) {
        if (target && target !== subject && confidence >= 0 && siblingWords(value)) out.set(subject, (out.get(subject) ?? new Set()).add(target));
      }
    }
  }
  return out;
}

/** Every tie of a kind ever stated and not ruled out: `Map(id → Set(id))`. */
function tiedBy(facts, states) {
  const out = new Map();
  for (const map of [facts.base, facts.said]) {
    for (const [key, entries] of map) {
      if (!key.startsWith(`${states} `)) continue;
      const subject = key.slice(states.length + 1);
      for (const { target, confidence } of entries) {
        if (!target || confidence < 0) continue;
        if (!out.has(subject)) out.set(subject, new Set());
        out.get(subject).add(target);
      }
    }
  }
  return out;
}

/** Every tie of a kind a person ever had, each as it was last known. */
function ever(facts, states, subject) {
  const ends = (facts.said.get(`${states} ${subject}`) ?? []).map((entry) => entry.to).filter((to) => to !== null);
  const out = new Map();
  for (const day of [Infinity, ...ends.sort((a, b) => b - a)]) for (const row of heldAll(facts, states, subject, day)) if (!out.has(row.target)) out.set(row.target, row);
  return [...out.values()];
}

/**
 * Everybody tied to `roots`: `{ facts, people: Set, parents: Map(child → [{ id, …heldAll }]),
 * kids: Map(parent → Set), partners: Map(person → Map(partner → heldAll)), siblings: Map(person →
 * Set) }`, a child's parents the surest first, `siblings` those the case only has in words.
 */
export function readFamily(facts, roots) {
  const { entities } = facts.scene;
  const children = tiedBy(facts, 'parent-of');
  const together = tiedBy(facts, 'partner-of');
  const siblings = siblingsBy(facts);
  const above = new Map();
  for (const [parent, own] of children) for (const kid of own) above.set(kid, [...(above.get(kid) ?? []), parent]);
  const people = new Set();
  const next = [...roots];
  while (next.length) {
    const id = next.shift();
    if (people.has(id) || !entities[id]) continue;
    people.add(id);
    next.push(...(above.get(id) ?? []), ...(together.get(id) ?? []), ...(children.get(id) ?? []), ...(siblings.get(id) ?? []));
  }
  const parents = new Map();
  const kids = new Map();
  const partners = new Map();
  for (const id of people) {
    for (const row of ever(facts, 'parent-of', id)) {
      if (!people.has(row.target) || row.target === id) continue;
      parents.set(row.target, [...(parents.get(row.target) ?? []), { ...row, id }]);
      kids.set(id, (kids.get(id) ?? new Set()).add(row.target));
    }
    for (const row of ever(facts, 'partner-of', id)) {
      if (people.has(row.target) && row.target !== id) partners.set(id, (partners.get(id) ?? new Map()).set(row.target, row));
    }
  }
  for (const rows of parents.values()) rows.sort((a, b) => Number(a.disputed) - Number(b.disputed) || b.confidence - a.confidence || (a.id < b.id ? -1 : 1));
  return { facts, people, parents, kids, partners, siblings };
}

/**
 * The couples and the children under them, `{ unions, others }`:
 *
 *   unions   `[{ id, a, b, kids: [{ id, confidence, disputed, … }], tie, since, until, ghost }]`, `b`
 *            null when only one parent is known, `tie` null when nothing says the two were together.
 *            A `ghost` one stands for parents nobody knows, its `a` an id of no entity; a child
 *            placed by a brother or a sister alone says whose in `beside`
 *   others   `[{ parent, child, confidence, … }]`: who else is said to be a child's parent
 */
export function readUnions({ people, parents, partners, siblings = new Map() }) {
  const unions = new Map();
  const of = (a, b) => {
    const id = b ? pairOf(a, b) : a;
    if (!unions.has(id)) unions.set(id, { id, a, b, kids: [], tie: null, since: null, until: null });
    return unions.get(id);
  };
  const others = [];
  for (const child of people) {
    const rows = parents.get(child) ?? [];
    if (!rows.length) continue;
    const [first, second] = bothOf(rows, partners);
    of(first.id, second?.id ?? null).kids.push({ ...lessSure(first, second), id: child });
    for (const row of rows) if (row !== first && row !== second) others.push({ ...row, parent: row.id, child });
  }
  for (const [id, own] of partners) {
    for (const [other, row] of own) Object.assign(of(id, other), { tie: row, since: row.since, until: row.until });
  }
  placeSiblings(people, siblings, unions);
  return { unions: [...unions.values()], others };
}

/** Of all who are said to be somebody's parents the two drawn: the surest, and of those as sure, two who were together. */
function bothOf(rows, partners) {
  const sure = (row) => (row ? (row.disputed ? 0 : 10) + row.confidence : -1);
  const against = (one, other) => one.rivals.some((rival) => rival.subject === other.id) || other.rivals.some((rival) => rival.subject === one.id);
  const together = ([one, other]) => Number(Boolean(other && partners.get(one.id)?.has(other.id)));
  return rows.filter((row) => sure(row) === sure(rows[0]))
    .flatMap((one) => [...rows.filter((other) => other !== one && !against(one, other)), null].map((other) => [one, other]))
    .sort((x, y) => sure(y[1]) - sure(x[1]) || together(y) - together(x))[0];
}

/**
 * Put whoever is only called a brother or a sister beside the one they are called so of, and those
 * said of them in turn. Words place nobody under themselves: said of their own descendant, they
 * place nothing.
 */
function placeSiblings(people, siblings, unions) {
  const under = new Map([...unions.values()].flatMap((union) => union.kids.map((kid) => [kid.id, union])));
  const kid = (id, beside) => ({ id, beside, confidence: 0, disputed: false, rivals: [] });
  const siblingsOf = (id) => [...(siblings.get(id) ?? [])].filter((other) => people.has(other));
  /** Whether the two of a couple are this person, or come after them. */
  const after = (union, id) => {
    const over = new Set([union]);
    for (const { a, b } of over) {
      if (a === id || b === id) return true;
      for (const head of [a, b]) if (under.has(head)) over.add(under.get(head));
    }
    return false;
  };
  const known = [...people].filter((id) => under.has(id));
  for (const id of known) {
    const union = under.get(id);
    for (const other of siblingsOf(id)) {
      if (under.has(other) || after(union, other)) continue;
      union.kids.push(kid(other, id));
      under.set(other, union);
      known.push(other);
    }
  }
  for (const start of people) {
    if (under.has(start)) continue;
    const group = new Set([start]);
    for (const id of group) for (const other of siblingsOf(id)) if (!under.has(other)) group.add(other);
    if (group.size < 2) continue;
    const id = `parents of ${start}`;
    const union = { id, a: id, b: null, kids: [...group].map((each) => kid(each, siblingsOf(each).find((other) => group.has(other)))), tie: null, since: null, until: null, ghost: true };
    unions.set(id, union);
    for (const each of group) under.set(each, union);
  }
}
/** Of a child's two ties the line shows the less sure, so that it never says more than it knows. */
const lessSure = (a, b) => (!b || a.disputed || (!b.disputed && a.confidence <= b.confidence) ? a : b);

/**
 * When people come and go: `Map(id → { from, to })`, `from` guessed for one nobody dated (after
 * their parents, or with the first partner or child who is), null when nothing helps.
 */
export function livesOf({ facts, people, parents, kids, partners }) {
  const { entities } = facts.scene;
  const known = (ids) => [...ids].map((id) => born(entities[id])).filter((day) => day !== null);
  const lives = new Map();
  for (const id of people) {
    let from = born(entities[id]);
    if (from === null) {
      const after = known((parents.get(id) ?? []).map((row) => row.id));
      const beside = known([...(partners.get(id)?.keys() ?? []), ...(kids.get(id) ?? [])]);
      from = after.length ? Math.max(...after) + 1 : beside.length ? Math.min(...beside) : null;
    }
    lives.set(id, { from, to: died(entities[id]) });
  }
  return lives;
}
export const isHere = (life, day) => life.from === null || life.from <= day;
export const isLate = (life, day) => life.to !== null && life.to <= day;

/** Whether a couple is one by a day: since the day given, else since their first child, else always. */
export function isMade({ since, kids }, lives, day) {
  if (since !== null) return since <= day;
  const births = kids.map((kid) => lives.get(kid.id)?.from ?? null).filter((from) => from !== null);
  return !births.length || Math.min(...births) <= day;
}
export const isOver = ({ until }, day) => until !== null && until < day;

/** What a card says of somebody's years: "1951 to 2019", "Born 1984", "Died 2019", or nothing. */
export function yearsOf(entity, day) {
  const year = (raw) => /^\d{4}/.exec(String(raw ?? ''))?.[0] ?? '';
  const from = year(entity?.attrs?.born);
  const last = died(entity);
  if (last !== null && last <= day) return from ? `${from} to ${year(entity.attrs.died)}` : `Died ${year(entity.attrs.died)}`;
  return from ? `Born ${from}` : '';
}
