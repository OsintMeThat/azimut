/**
 * What Save online says, in one place: the button beside the case's name, its panel, a case
 * brought back and two people's work put together all count and date things the same way.
 *
 * Nothing here reads or writes anything. The names of what a case holds come from the app's own
 * list (`entityTypes.svelte.js`), so a type added there is counted here in its own word.
 */
import { entityLabel } from './entityTypes.svelte.js';
import { formatSize } from './trash.js';

/** A size, as the Trash and a bundle say it. */
export const sizeSaid = formatSize;

const NUMBERS = ['no', 'one', 'two', 'three', 'four', 'five', 'six', 'seven', 'eight', 'nine', 'ten', 'eleven', 'twelve'];
/** A small count in a sentence: "two", then digits past twelve. */
export const numberWord = (n) => NUMBERS[n] ?? String(n);

const count = (n, one, many) => `${n} ${n === 1 ? one : many}`;
/** "a, b and c". */
const listed = (parts) => (parts.length < 2 ? parts.join('') : `${parts.slice(0, -1).join(', ')} and ${parts.at(-1)}`);
export const capital = (text) => `${text.slice(0, 1).toUpperCase()}${text.slice(1)}`;
/** A sentence of the server's, which starts small and ends without its point. */
export function sentence(text) {
  const said = String(text ?? '').trim();
  return said ? `${capital(said)}${/[.!?]$/.test(said) ? '' : '.'}` : '';
}

// -- what a case holds, and what changed in it --------------------------------------------------

/** The kinds whose word is not their label with an s: one, several. The server says a media that is
 *  not a picture as what it is (`engine/saves/changes.py`). */
const NOUNS = {
  media: ['picture', 'pictures'],
  audio: ['recording', 'recordings'],
  file: ['other file', 'other files'],
  'analysis-view': ['saved view', 'saved views'],
  person: ['person', 'people'],
  aircraft: ['aircraft', 'aircraft'],
  'inspect-session': ['Inspect session', 'Inspect sessions'],
  'landmark-search': ['Landmarks search', 'Landmarks searches'],
  'horizon-view': ['Horizon view', 'Horizon views'],
  'horizon-find': ['Horizon search', 'Horizon searches'],
  'compare-session': ['Compare session', 'Compare sessions'],
  'analysis-follow-up': ['Detect routine', 'Detect routines'],
  publication: ['book or report', 'books and reports'],
  ip: ['IP address', 'IP addresses'],
};

function plural(word) {
  if (/[^aeiou]y$/.test(word)) return `${word.slice(0, -1)}ies`;
  return /(s|x|ch|sh)$/.test(word) ? `${word}es` : `${word}s`;
}

function nouns(type) {
  if (NOUNS[type]) return NOUNS[type];
  const word = String(entityLabel(type)).replaceAll('-', ' ').toLowerCase();
  return [word, plural(word)];
}

/** "3 proofs", "1 IP address". */
export function thingWords(type, n) {
  return count(n, ...nouns(type));
}

/** What an analyst names first when asked what is in a case. */
const FIRST = ['media', 'video', 'proof', 'note', 'place', 'person'];

/**
 * What a case holds: "22 pictures, 3 videos, 4 proofs and 31 more things".
 * `contents` is `{type: count}`; `most` is how many kinds are named before the rest is counted.
 */
export function contentWords(contents, { most = 4 } = {}) {
  const rows = Object.entries(contents ?? {}).filter(([, n]) => n > 0);
  const rank = (type) => (FIRST.includes(type) ? FIRST.indexOf(type) : FIRST.length);
  rows.sort(([a, x], [b, y]) => rank(a) - rank(b) || y - x || a.localeCompare(b));
  const named = rows.length > most + 1 ? rows.slice(0, most) : rows;
  const rest = rows.slice(named.length).reduce((sum, [, n]) => sum + n, 0);
  const parts = named.map(([type, n]) => thingWords(type, n));
  if (rest) parts.push(`${rest} more things`);
  return parts.length ? listed(parts) : 'Nothing yet';
}

const VERBS = [['added', 'added'], ['changed', 'changed'], ['removed', 'deleted']];

/**
 * What changed, as the server counts it (`Said`): "2 pictures added, 1 proof and 1 note
 * changed". The kinds that count most come first, and past `most` of them the rest is one number.
 */
export function changeWords(said, { most = 6 } = {}) {
  if (!said) return '';
  let left = most;
  const groups = [];
  for (const [field, verb] of VERBS) {
    const rows = (said.entries ?? []).filter((row) => row[field] > 0);
    if (!rows.length) continue;
    const room = Math.max(1, left);
    const named = rows.length > room ? rows.slice(0, room) : rows;
    left -= named.length;
    const rest = rows.slice(named.length).reduce((sum, row) => sum + row[field], 0);
    const parts = named.map((row) => thingWords(row.type, row[field]));
    if (rest) parts.push(`${rest} more`);
    groups.push(`${listed(parts)} ${verb}`);
  }
  if (said.links) groups.push(`${count(said.links, 'link', 'links')} changed`);
  // folders, tasks, settings of the case, or everything when the last list was lost
  if (!groups.length) return said.other ? 'Tasks, folders or settings changed' : '';
  return groups.join(', ');
}

// -- when, who, how much ------------------------------------------------------------------------

const DAY = 86400000;
const midnight = (date) => new Date(date.getFullYear(), date.getMonth(), date.getDate()).getTime();

/**
 * A moment on this computer's clock: "18:42" today, "Thursday 18:42" in the week, "12 March 18:42"
 * before, "12 March 2025" another year. `short` leaves the hour out past the week.
 */
export function whenSaid(iso, now = new Date(), { short = false } = {}) {
  const at = new Date(iso);
  if (Number.isNaN(at.getTime())) return '';
  const hour = `${String(at.getHours()).padStart(2, '0')}:${String(at.getMinutes()).padStart(2, '0')}`;
  const days = Math.round((midnight(now) - midnight(at)) / DAY);
  if (days === 0) return hour;
  if (days > 0 && days < 7) return `${at.toLocaleDateString('en-GB', { weekday: 'long' })} ${hour}`;
  if (at.getFullYear() !== now.getFullYear()) {
    return at.toLocaleDateString('en-GB', { day: 'numeric', month: 'long', year: 'numeric' });
  }
  const day = at.toLocaleDateString('en-GB', { day: 'numeric', month: 'long' });
  return short ? day : `${day} ${hour}`;
}

/**
 * Who made a save that is not from this computer. The analyst's own name on it is their other
 * computer; no name on it is somebody who gave none.
 */
export function whoSaid(save, me = '') {
  const by = String(save?.by ?? '').trim();
  if (by && by !== String(me ?? '').trim()) return by;
  return by ? 'your other computer' : 'another computer';
}

/** The press that sends: its size when it says something, never "Save 0 B". */
export function saveLabel(bytes, verb = 'Save') {
  return bytes >= 1024 * 1024 ? `${verb} ${sizeSaid(bytes)}` : verb;
}

// -- a run --------------------------------------------------------------------------------------

/** How far a run is, from 0 to 1, or null while it cannot say. */
export function runShare(run) {
  return run?.total > 0 ? Math.min(1, Math.max(0, run.done / run.total)) : null;
}

const RUN_VERBS = { save: 'Saving', share: 'Sharing', get: 'Getting it', join: 'Putting together', bring: 'Bringing it back' };

/** The button's words while a run goes: "Saving 43%". */
export function runWords(run) {
  const verb = RUN_VERBS[run?.kind] ?? 'Working';
  const share = ['sending', 'fetching'].includes(run?.stage) ? runShare(run) : null;
  return share === null ? verb : `${verb} ${Math.floor(share * 100)}%`;
}

/** The panel's sentence on the step a run is at: "Sending 43 MB of 412 MB to Google Drive". */
export function stageWords(run, placeName = '') {
  const amount = run?.total > 0 ? `${sizeSaid(run.done)} of ${sizeSaid(run.total)}` : 'it';
  switch (run?.stage) {
    case 'reading': return 'Reading the case';
    case 'sending': return `Sending ${amount}${placeName ? ` to ${placeName}` : ''}`;
    case 'checking': return 'Checking that everything arrived';
    case 'fetching': return `Fetching ${amount}${placeName ? ` from ${placeName}` : ''}`;
    case 'opening': return 'Opening it';
    case 'applying': return 'Writing it into the case';
    default: return 'Working';
  }
}

/** "in Google Drive", "in kestrel/azimut-cases", "" for a place with no name. */
export const placeSaid = (name) => (name ? `in ${name}` : '');

/** Why a whole case takes long to send, and that it does once: `contents` is the server's. */
export function wholeWords(contents) {
  const { bytes = 0, videos = 0 } = contents ?? {};
  const mostly = videos * 2 > bytes && videos >= 1024 * 1024 ? `, ${sizeSaid(videos)} of it videos` : '';
  return `The whole case goes once${mostly}. After that, a save only sends what changed.`;
}

/** What a finished save says: every file counted against what the case held. */
export function savedWords(result, placeName = '') {
  const files = result?.files ?? 0;
  const expected = result?.expected ?? files;
  const where = placeName ? ` ${placeSaid(placeName)}` : '';
  if (files === expected) return `${files === 1 ? 'The 1 file is' : `All ${files} files are`}${where}, checked.`;
  return `${files} of ${expected} files are${where}, checked. The rest went while the case was read: save again for them.`;
}

/** The line under one save of the list: "Everything, 412 MB", "4 changes, 9 MB". */
export function saveLine(save) {
  const size = save?.sent >= 1024 ? `, ${sizeSaid(save.sent)}` : '';
  return `${save?.changes ? count(save.changes.count ?? 0, 'change', 'changes') : 'Everything'}${size}`;
}

/**
 * What a trouble with the place asks of the analyst: the case's `password` once more on this
 * computer, a `token` GitHub takes, the `place` chosen again, or only to look `again`, for a
 * network or a disk that comes back by itself.
 */
export function troubleAsks(error, place) {
  if (/password again/.test(error)) return 'password';
  if (place?.kind === 'github') return /token/.test(error) && !/hourly/.test(error) ? 'token' : 'again';
  return /^the folder .* is not there/i.test(error) ? 'place' : 'again';
}

// -- the button --------------------------------------------------------------------------------

/**
 * What the button beside the case's name says, from the case's state (`GET …/online`).
 *
 * `face` draws the icon: `idle` (the slip is in the tray), `due` (something waits to go), `theirs`
 * (somebody else's work is there) or `busy`. `lead` is the part of the words that stands out, a
 * count or a name, and `act` is what the panel's main press will be.
 */
export function buttonWords(state, { run = null, now = new Date() } = {}) {
  const said = (face, act, before, lead, text, title) => ({ face, act, before, lead, text, title, share: null });
  if (run?.state === 'running') {
    return { ...said('busy', 'run', '', '', runWords(run), 'See how far it is'), share: runShare(run) };
  }
  if (!state) return null;
  if (!state.linked || !state.place) {
    return said('idle', 'first', '', '', 'Save online', 'Save the whole case, locked, where you choose');
  }
  const { theirs, due, last } = state;
  if (theirs) {
    const who = whoSaid(theirs, state.me);
    if (due) return said('theirs', 'mine-first', '', '', 'Save mine too', `${capital(who)} saved this case too`);
    const ready = theirs.readable && theirs.arrived;
    if (theirs.apart && ready) {
      return said('theirs', 'join', 'Put together with ', who, '', 'Bring both versions into one case');
    }
    return said('theirs', !theirs.readable ? 'newer' : ready ? 'get' : 'arriving', '', capital(who),
      ` saved ${whenSaid(theirs.at, now, { short: true })}`, 'See what is new in it');
  }
  if (due) {
    const day = state.remind && last?.at ? whenSaid(last.at, now, { short: true }).replace(/ \d\d:\d\d$/, '') : '';
    return said('due', 'save', '', String(Math.max(1, due.count ?? 1)), ` to save${day ? ` since ${day}` : ''}`,
      'See what changed since the last save');
  }
  return said('idle', 'saved', '', '', `Saved ${whenSaid(last?.at, now, { short: true })}`.trim(), 'Everything here is saved');
}
