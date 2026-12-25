import { describe, expect, it, vi } from 'vitest';

vi.mock('./api.js', () => ({ api: { get: vi.fn(async () => []) } }));
const { alsoDecides, answerRest, answersKept, apart, comingWords, forgetAnswers, joinSummary, joinedWords, keepAnswers, nextAsked, passage, question, readable, removedAnswer,
  renamedWords, sides, unanswered } = await import('./joinWords.js');

const heron = sides({ by: 'Heron' }, 'Kestrel');
const place = { id: 'a', name: 'The launch', options: ['mine', 'theirs'], show: { kind: 'position' }, mark: 'm1' };
const note = { id: 'b', name: 'Shoreline', options: ['mine', 'theirs', 'both'], show: { kind: 'text' }, mark: 'm2' };
const gone = { id: 'c', name: 'Old pier', options: ['mine', 'theirs'], show: { kind: 'removed', by: 'theirs' } };

describe('who the other one is', () => {
  it('is named, is the analyst on another computer, or has given no name', () => {
    expect(heron).toMatchObject({ title: 'Heron worked on this case too', mine: 'You', theirs: 'Heron', restTheirs: 'Heron’s for the rest' });
    expect(sides({ by: 'Kestrel' }, 'Kestrel')).toMatchObject({ title: 'You worked on this case on your other computer too', mine: 'This computer', theirs: 'Other computer' });
    expect(sides({ by: 'Kestrel', mine: true }, '')).toMatchObject({ own: true });
    expect(sides({ by: ' ' }, '')).toMatchObject({ title: 'Somebody else worked on this case too', theirs: 'Them' });
  });

  it('is who the rest is said of', () => {
    expect(renamedWords({ from: 'launch.jpg', to: 'launch (2).jpg' }, heron)).toBe('Heron’s “launch.jpg” is now “launch (2).jpg”.');
    expect(joinedWords(sides({}, ''))).toBe('Their work is in this case');
    expect(joinedWords(sides({ mine: true }))).toBe('Both computers’ work is in this case');
  });
});

describe('what comes in by itself', () => {
  const now = new Date(2026, 11, 25, 15, 0);
  const since = new Date(2026, 11, 23, 11, 20).toISOString();
  const coming = { count: 16, links: 0, other: false, entries: [{ type: 'media', added: 12, changed: 0, removed: 0 }, { type: 'place', added: 3, changed: 0, removed: 0 }, { type: 'proof', added: 1, changed: 0, removed: 0 }] };

  it('is counted, with what is left to answer', () => {
    expect(joinSummary({ since, coming, choices: [place, note] }, heron, now)).toBe('You both started from Wednesday 11:20. 16 things are new and come in by themselves. Two need you.');
    expect(joinSummary({ since: null, coming: { count: 1, entries: [{ type: 'note', added: 0, changed: 1, removed: 0 }] }, choices: [place] }, heron)).toBe('One thing comes in by itself. One needs you.');
    expect(joinSummary({ since: null, coming: { count: 0, entries: [] }, choices: [] }, heron)).toBe('Nothing needs you.');
  });

  it('is listed past the pictures already shown', () => {
    expect(comingWords(coming, 5)).toEqual(['and 7 pictures, 1 proof and 3 places']);
    expect(comingWords({ entries: [{ type: 'media', added: 5, changed: 0, removed: 0 }] }, 5)).toEqual([]);
    expect(comingWords({ entries: [{ type: 'note', added: 0, changed: 2, removed: 1 }], links: 3 }, 0)).toEqual(['2 notes changed, 1 note deleted, 3 links changed']);
    expect(comingWords(null)).toEqual([]);
  });
});

describe('a question', () => {
  it('asks for what it is', () => {
    expect(question(place, heron)).toBe('Where is “The launch”?');
    expect(question(note, heron)).toBe('What does “Shoreline” say?');
    expect(question(gone, heron)).toBe('Heron deleted “Old pier”, you changed it');
    expect(question({ ...gone, show: { kind: 'removed', by: 'mine' } }, sides({}, ''))).toBe('You deleted “Old pier”, they changed it');
    expect(question(gone, sides({ mine: true }))).toBe('Other computer: deleted “Old pier”. This computer: changed it.');
  });

  it('reads a passage as the page shows it', () => {
    expect(passage('By [[entity:e_1|@harbor_watch]], see ![[media:e_2|quay.jpg]] [1].')).toBe('By @harbor_watch, see quay.jpg [1].');
    expect(passage('# Shoreline\n\n**Two** launches, #7 and 2 ** 3.')).toBe('Shoreline\n\nTwo launches, #7 and 2 ** 3.');
    expect(passage('- A bridge\n  - [x] seen\n- [ ] dated\n\n> [!confirmed] The bridge is\n> at 33.7, -118.2.')).toBe('• A bridge\n  ☑ seen\n☐ dated\n\nThe bridge is\nat 33.7, -118.2.');
    expect(passage(undefined)).toBe('');
  });

  it('shows the marks themselves where nothing else differs', () => {
    const said = { kind: 'text', before: '# Quay', mine: 'It was **gone**.', theirs: 'It was gone.', after: '' };
    expect(readable(said)).toEqual(said);
    expect(readable({ ...said, theirs: 'It was **there**.' })).toMatchObject({ before: 'Quay', mine: 'It was gone.', theirs: 'It was there.' });
  });

  it('sets the words that differ apart from the ones both have', () => {
    const cut = apart('The launch left the quay at 11:20, going north.', 'The launch left the quay at 11:35, going slowly north.');
    expect(cut.mine).toEqual([{ text: 'The launch left the quay at', same: true }, { text: ' 11:20,', same: false }, { text: ' going north.', same: true }]);
    expect(cut.theirs.filter((one) => !one.same).map((one) => one.text)).toEqual([' 11:35,', ' slowly']);
    expect(cut.theirs.map((one) => one.text).join('')).toBe('The launch left the quay at 11:35, going slowly north.');
  });

  it('leaves two wordings with little in common whole', () => {
    expect(apart('Seen at the quay', 'Never left port')).toEqual({ mine: [{ text: 'Seen at the quay', same: false }], theirs: [{ text: 'Never left port', same: false }] });
    expect(apart('Gone', '').theirs).toEqual([{ text: '', same: false }]);
    const long = Array.from({ length: 900 }, (_, i) => `w${i}`);
    const cut = apart(long.join(' '), long.with(450, 'other').join(' '));
    expect(cut.theirs.filter((one) => !one.same)).toEqual([{ text: ' other', same: false }]);
  });

  it('says what each answer to a deletion does', () => {
    expect(removedAnswer(gone, 'theirs', heron)).toBe('Leave it out');
    expect(removedAnswer(gone, 'mine', heron)).toBe('Keep it, with your changes');
    expect(removedAnswer({ show: { by: 'mine' } }, 'theirs', heron)).toBe('Keep it, with Heron’s changes');
  });

  it('is followed by the next one without an answer, round to the start', () => {
    const all = [place, note, gone];
    expect(nextAsked(all, { a: 'mine' }, 'a')).toBe('b');
    expect(nextAsked(all, { b: 'mine', c: 'mine' }, 'c')).toBe('a');
    expect(nextAsked(all, { a: 'mine', b: 'mine', c: 'mine' }, 'c')).toBe('c');
    expect(unanswered(all, { b: 'both' }).map((one) => one.id)).toEqual(['a', 'c']);
  });

  it('left with the rest leaves the ones already answered alone', () => {
    expect(answerRest([place, note, gone], { b: 'both' }, 'theirs')).toEqual({ a: 'theirs', b: 'both', c: 'theirs' });
  });
});

describe('what a question does not show', () => {
  it('is counted where the same answer decides it', () => {
    expect(alsoDecides(note)).toBe('');
    expect(alsoDecides({ ...note, more: 1 })).toBe('This answer also goes for one other passage not shown here.');
    expect(alsoDecides({ ...gone, show: { kind: 'values' }, more: 2 })).toBe('This answer also goes for two other differences not shown here.');
  });
});

describe('answers given before Later', () => {
  it('come back for the same questions, not for one that moved, even where it does not show', () => {
    keepAnswers('case', [place, note], { a: 'mine', b: 'both' });
    const moved = { ...place, mark: 'm9' };
    expect(answersKept('case', [moved, note, gone])).toEqual({ b: 'both' });
    expect(answersKept('another', [note])).toEqual({});
    forgetAnswers('case');
    expect(answersKept('case', [note])).toEqual({});
  });
});
