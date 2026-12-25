/**
 * A statement of the wall as a sentence: what the Timeline, the Board and Details show for it.
 *
 * The words are kept as the statement's own text when it is filed, so they read whole without
 * the wall. `target` is a name, or empty when the case says there is none from that day.
 */
const SAYS = {
  'part-of': (who, target) => (target ? `${who} is part of ${target}` : `${who} is no longer under any unit`),
  'led-by': (who, target) => (target ? `${target} leads ${who}` : `${who} has no known leader`),
  'based-at': (who, target, { value }) => (target ? `${who} ${{ home: 'lives at', work: 'works at', site: 'has a site at' }[value] ?? 'is based at'} ${target}` : `${who} has no known ${value === 'home' ? 'home' : 'base'}`),
  'seen-at': (who, target) => `${who} was seen at ${target}`,
  named: (who, target) => `${who} is now called ${target}`,
  ended: (who, target, { condition }) => `${who} was ${condition === 'destroyed' ? 'destroyed' : target ? `merged into ${target}` : 'disbanded'}`,
  'member-of': (who, target) => `${who} belongs to ${target}`,
  'parent-of': (who, target) => `${who} is a parent of ${target}`,
  'partner-of': (who, target) => `${who} is the partner of ${target}`,
  'associated-with': (who, target) => `${who} is tied to ${target}`,
  owns: (who, target) => `${who} owns ${target}`,
  uses: (who, target) => `${who} uses ${target}`,
};

const LOST = { destroyed: 'lost', damaged: 'had damaged', abandoned: 'left behind' };

/** Whose `value` is words of its own, said after the rest: "owns Halven Freight, 60 %". */
const WORDED = new Set(['led-by', 'member-of', 'partner-of', 'associated-with', 'owns', 'uses']);
/** Words that already lead to the other name, "brother of", and those that are a verb, "works with". */
const LEADING_ON = /\s(?:of|to|with|by|for|at|in|from|near)$/i;
const A_VERB = /^\p{L}+(?<!s)s(?:$|\s(?!of\b))/iu;
/** Where one word alone is taken for a verb, "knows", and those of them that are not: what two people are to each other. */
const ONE_WORD = new Set(['associated-with', 'led-by', 'uses']);
const PLURAL = /^(?:friends|cousins|colleagues|partners|associates|siblings|brothers|sisters|twins|neighbou?rs|rivals|lovers|relatives|allies|enemies|acquaintances|contacts|\p{L}*mates|sweethearts|spouses|exes)$/iu;
const isVerb = (words) => A_VERB.test(words) && !PLURAL.test(words);
/**
 * A tie in the words somebody typed for it, "Radko Vescar, brother of Oren Falk", "Ilen Corin knows
 * Oren Falk", or '' when they do not lead to a name. Who leads is named before what is led.
 */
export function ownReading(states, who, target, value) {
  const words = String(value ?? '').trim();
  const verb = isVerb(words);
  if (!WORDED.has(states) || !(LEADING_ON.test(words) || (verb && ONE_WORD.has(states) && !/\s/.test(words)))) return '';
  const [first, last] = states === 'led-by' ? [target, who] : [who, target];
  return `${first}${verb ? '' : ','} ${words} ${last}`;
}

export function sentence(states, who, target, { count = null, condition = null, value = null } = {}) {
  if (states === 'equipped-with') {
    const many = count ? `${count} × ${target}` : target;
    return LOST[condition] ? `${who} ${LOST[condition]} ${many}` : `${who} has ${many}`;
  }
  const own = target && ownReading(states, who, target, value);
  if (own) return own;
  const said = SAYS[states]?.(who, target, { condition, value }) ?? `${who}: ${target}`;
  return value && target && WORDED.has(states) ? `${said}, ${value}` : said;
}

/** An act of several steps stopped because its wall was left, and what it had filed by then: the labels of its steps. */
export function cutShort(label, filed) {
  const more = filed.length - 3;
  const list = `${filed.slice(0, 3).join('; ')}${more > 0 ? ` and ${more} more` : ''}`;
  return `“${label}” was stopped as you left the wall. ${filed.length ? `Done in the case before that: ${list}. The rest was not.` : 'Nothing was filed in the case.'}`;
}

/**
 * A tie of the case in the few words written on its line, read from its `from` to its `to`.
 * The registry's own sentence ("is a member of") says it whole; a line has room for less.
 */
const ON_A_LINE = {
  'part-of': 'part of', 'member-of': 'member of', leads: 'leads', 'based-at': 'based at', 'associated-with': 'tied to',
  'parent-of': 'parent of', 'partner-of': 'partner of', owns: 'owns', uses: 'uses', 'appears-in': 'seen in', posted: 'posted',
  'located-at': 'recorded at', depicts: 'shows', 'sited-at': 'sited at', 'same-site-as': 'same site', 'instance-of': 'is a',
  'in-network': 'in network', 'same-image-as': 'same image', mentions: 'mentions', 'equipped-with': 'has', ended: 'merged into', 'seen-at': 'seen at',
};
const PLACES = { home: 'lives at', work: 'works at', site: 'has a site at' };
const COUPLES = { married: 'married to', engaged: 'engaged to', divorced: 'divorced from', separated: 'separated from' };
const JOINED = /(?:^|\s)(?:at|of|in|for|with|by|to|from|near)$/i;
/** The same once a tie has words of its own ("accountant", "60 %", "brother of"). */
const OWN_WORDS = {
  'based-at': (own) => PLACES[own] ?? ON_A_LINE['based-at'],
  'partner-of': (own) => COUPLES[own.toLowerCase()] ?? own,
  'member-of': (own) => (JOINED.test(own) ? own : `${own} at`),
  leads: (own) => (JOINED.test(own) || isVerb(own) ? own : `leads, ${own}`),
  owns: (own) => (/^\d/.test(own) ? `owns ${own}` : JOINED.test(own) ? own : `owns, ${own}`),
  uses: (own) => (/^\p{L}+s$/u.test(own.split(' ')[0]) ? own : `uses, ${own}`),
};
export function lineWords(type, own = null) {
  const said = String(own ?? '').trim();
  if (said) return OWN_WORDS[type]?.(said) ?? said;
  return ON_A_LINE[type] ?? String(type).replace(/-/g, ' ');
}
