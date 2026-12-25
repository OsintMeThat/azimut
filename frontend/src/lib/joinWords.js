/**
 * What the view that puts two people's work together says (`components/saves/JoinWork.svelte`):
 * who the other one is, what comes in by itself, and each thing both changed as a question.
 */
import { capital, changeWords, contentWords, numberWord, whenSaid } from './saveWords.js';

/**
 * Who made the other version. `title` heads the view; `mine` and `theirs` name each side of a
 * question, `of` the other one's things. The analyst's own name on it is their other computer.
 */
export function sides({ by = '', mine = false } = {}, me = '') {
  const name = String(by ?? '').trim();
  if (mine || (name && name === String(me ?? '').trim())) {
    return { title: 'You worked on this case on your other computer too', mine: 'This computer', theirs: 'Other computer',
      allMine: 'All from this computer', allTheirs: 'All from the other', restMine: 'This computer for the rest',
      restTheirs: 'The other for the rest', both: 'Both', own: true };
  }
  if (!name) {
    return { title: 'Somebody else worked on this case too', mine: 'You', theirs: 'Them', allMine: 'All mine',
      allTheirs: 'All theirs', restMine: 'Mine for the rest', restTheirs: 'Theirs for the rest', both: 'Both', own: false };
  }
  return { title: `${name} worked on this case too`, mine: 'You', theirs: name, allMine: 'All mine', allTheirs: `All ${name}’s`,
    restMine: 'Mine for the rest', restTheirs: `${name}’s for the rest`, both: 'Both', own: false };
}

const added = (said) => (said?.entries ?? []).every((row) => !row.changed && !row.removed);

/** "You both started from Friday 11:20. 16 things are new and come in by themselves. Two need you." */
export function joinSummary(plan, who, now) {
  const count = plan.coming?.count ?? 0;
  const asked = plan.choices?.length ?? 0;
  const parts = [];
  if (plan.since) parts.push(`${who.own ? 'Both' : 'You both'} started from ${whenSaid(plan.since, now)}.`);
  if (count) {
    const what = `${capital(numberWord(count))} ${count === 1 ? 'thing' : 'things'}`;
    const fresh = added(plan.coming) ? (count === 1 ? ' is new and' : ' are new and') : '';
    parts.push(`${what}${fresh} ${count === 1 ? 'comes in by itself' : 'come in by themselves'}.`);
  }
  if (asked) parts.push(`${capital(numberWord(asked))} ${asked === 1 ? 'needs' : 'need'} you.`);
  else parts.push('Nothing needs you.');
  return parts.join(' ');
}

/** What comes in beside the pictures shown: "and 7 pictures and videos, 3 places and 1 proof more". */
export function comingWords(coming, shown = 0) {
  if (!coming) return [];
  const fresh = {};
  for (const row of coming.entries ?? []) if (row.added) fresh[row.type] = row.added;
  if (fresh.media) fresh.media = Math.max(0, fresh.media - shown);
  const more = Object.values(fresh).some((n) => n > 0) ? contentWords(fresh) : '';
  const lines = more ? [shown ? `and ${more}` : `${capital(more)} added`] : [];
  const rest = changeWords({
    entries: (coming.entries ?? []).map((row) => ({ ...row, added: 0 })), links: coming.links, other: false,
  });
  if (rest) lines.push(capital(rest));
  return lines;
}

/** The other one's things: "Heron’s", "their", "the other computer’s". */
const possessive = (who) => (who.own ? 'the other computer’s' : who.theirs === 'Them' ? 'their' : `${who.theirs}’s`);

/** "Heron’s “launch.jpg” is now “launch (2).jpg”." */
export const renamedWords = (one, who) => `${capital(possessive(who))} “${one.from}” is now “${one.to}”.`;

/** Said once both are one case. */
export const joinedWords = (who) => (who.own ? 'Both computers’ work is in this case' : `${capital(possessive(who))} work is in this case`);

/** A choice as the question it is. */
export function question(choice, who) {
  const name = `“${choice.name}”`;
  switch (choice.show?.kind) {
    case 'position': return `Where is ${name}?`;
    case 'text': return `What does ${name} say?`;
    case 'picture': return `Which ${name}?`;
    case 'removed': {
      const [removed, changed] = choice.show.by === 'mine' ? [who.mine, who.theirs] : [who.theirs, who.mine];
      return `${who.own ? `${removed}: deleted ${name}. ${changed}: changed it.` : `${subject(removed)} deleted ${name}, ${subject(changed, true)} changed it`}`;
    }
    default: return `What is right for ${name}?`;
  }
}

const subject = (label, inside = false) => (label === 'You' ? (inside ? 'you' : 'You') : label === 'Them' ? (inside ? 'they' : 'They') : label);

/** A passage as it reads on the page: a link to something of the case is the name it goes by, and Markdown's marks are gone or drawn. */
export const passage = (text) => String(text ?? '')
  .replace(/!?\[\[[a-z-]+:[^\]|]*\|([^\]]*)\]\]/g, '$1')
  .replace(/^(?:>[ \t]?)+(?:\[![\w-]+\][+-]?[ \t]*)?/gm, '')
  .replace(/^#{1,6}[ \t]+/gm, '')
  .replace(/^([ \t]*)[-*+][ \t]+(?:\[([ xX])\][ \t]+)?/gm, (_, indent, box) => `${indent}${box === undefined ? '•' : box === ' ' ? '☐' : '☑'} `)
  .replace(/(\*\*|__)(?=\S)(.+?)(?<=\S)\1/g, '$2');

/** A `text` choice as it reads; where only the marks differ (a word made bold), as it is written. */
export function readable(said) {
  const read = passage(said.mine) === passage(said.theirs) ? (text) => String(text ?? '') : passage;
  return { ...said, before: read(said.before), mine: read(said.mine), theirs: read(said.theirs), after: read(said.after) };
}

const LONGEST = 400; // words compared one by one; past it only the shared start and end are found

/** Where both word lists agree, as two lists of booleans: the longest common run of words in order. */
function agreed(a, b) {
  const inA = a.map(() => false);
  const inB = b.map(() => false);
  if (a.length > LONGEST || b.length > LONGEST) return [inA, inB];
  const table = Array.from({ length: a.length + 1 }, () => new Uint16Array(b.length + 1));
  for (let i = a.length - 1; i >= 0; i--) {
    for (let j = b.length - 1; j >= 0; j--) table[i][j] = a[i] === b[j] ? table[i + 1][j + 1] + 1 : Math.max(table[i + 1][j], table[i][j + 1]);
  }
  for (let i = 0, j = 0; i < a.length && j < b.length;) {
    if (a[i] === b[j]) { inA[i++] = true; inB[j++] = true; } else if (table[i + 1][j] >= table[i][j + 1]) i++; else j++;
  }
  return [inA, inB];
}

const pieces = (words, same) => {
  const out = [];
  words.forEach((word, i) => {
    if (out.at(-1)?.same === same[i]) out.at(-1).text += word; else out.push({ text: word, same: same[i] });
  });
  return out;
};

/**
 * Two wordings cut where they part: `[{ text, same }]` for each side, so the words both have can
 * step back behind the ones that differ. Two wordings with little in common are left whole.
 */
export function apart(mine, theirs) {
  const a = mine.match(/\s*\S+/g) ?? [];
  const b = theirs.match(/\s*\S+/g) ?? [];
  let head = 0;
  while (head < a.length && head < b.length && a[head] === b[head]) head++;
  let tail = 0;
  while (tail < a.length - head && tail < b.length - head && a[a.length - 1 - tail] === b[b.length - 1 - tail]) tail++;
  const [midA, midB] = agreed(a.slice(head, a.length - tail), b.slice(head, b.length - tail));
  const whole = (mid) => [...Array(head).fill(true), ...mid, ...Array(tail).fill(true)];
  const sameA = whole(midA);
  const sameB = whole(midB);
  const shared = sameA.filter(Boolean).length;
  if (shared * 2 < Math.max(a.length, b.length)) return { mine: [{ text: mine, same: false }], theirs: [{ text: theirs, same: false }] };
  return { mine: pieces(a, sameA), theirs: pieces(b, sameB) };
}

/** What an answer decides beside what its question shows, or ''. */
export function alsoDecides({ more = 0, show } = {}) {
  if (!more) return '';
  const what = show?.kind === 'text' ? 'passage' : 'difference';
  return `This answer also goes for ${numberWord(more)} other ${what}${more === 1 ? '' : 's'} not shown here.`;
}

/** What each answer to a deletion does. */
export function removedAnswer(choice, side, who) {
  if (choice.show.by === side) return 'Leave it out';
  if (side === 'theirs') return `Keep it, with ${possessive(who)} changes`;
  return `Keep it, with ${who.own ? 'this computer’s' : 'your'} changes`;
}

/** The word of an answer in the list of questions. */
export const answerWord = (answer, who) => (answer === 'mine' ? who.mine : answer === 'theirs' ? who.theirs : answer === 'both' ? who.both : '');

/** Every question answered one way where it can be, the ones already answered left alone. */
export function answerRest(choices, answers, side) {
  const out = { ...answers };
  for (const choice of choices) if (!out[choice.id] && choice.options.includes(side)) out[choice.id] = side;
  return out;
}

export const unanswered = (choices, answers) => choices.filter((choice) => !answers[choice.id]);

/** The next question to ask after one: the next without an answer, round to the start. */
export function nextAsked(choices, answers, id) {
  const at = choices.findIndex((choice) => choice.id === id);
  const round = [...choices.slice(at + 1), ...choices.slice(0, at + 1)];
  return round.find((choice) => !answers[choice.id])?.id ?? id;
}

// -- the answers given before *Later* ----------------------------------------------------------

const kept = new Map();
/** The engine's own mark of all an answer decides, what the question does not show included. */
const mark = (choice) => `${choice.id}\n${choice.mark}`;

/** Remember what was answered, so *Later* costs nothing; a question that moved is asked again. */
export function keepAnswers(caseId, choices, answers) {
  kept.set(caseId, new Map(choices.filter((one) => answers[one.id]).map((one) => [mark(one), answers[one.id]])));
}

export function answersKept(caseId, choices) {
  const had = kept.get(caseId);
  if (!had) return {};
  return Object.fromEntries(choices.filter((one) => had.has(mark(one))).map((one) => [one.id, had.get(mark(one))]));
}

export const forgetAnswers = (caseId) => kept.delete(caseId);
