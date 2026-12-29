import { readFileSync } from 'node:fs';
import { beforeAll, describe, expect, it, vi } from 'vitest';

vi.mock('./api.js', () => ({
  api: {
    get: async () => [
      { type: 'proof', label: 'Proof' }, { type: 'note', label: 'Note' }, { type: 'place', label: 'Place' },
      { type: 'library', label: 'Library' }, { type: 'person', label: 'Person' }, { type: 'map-layer', label: 'Map layer' },
      { type: 'media', label: 'Media' }, { type: 'capture', label: 'Capture' }, { type: 'claim', label: 'Claim' },
    ],
  },
}));

const { loadEntityTypes } = await import('./entityTypes.svelte.js');
const {
  buttonWords, changeWords, contentWords, numberWord, runShare, runWords, savedWords, saveLabel, saveLine, sentence,
  placeSaid, stageWords, thingWords, troubleAsks, whenSaid, whoSaid, wholeWords,
} = await import('./saveWords.js');

beforeAll(() => loadEntityTypes());

const row = (type, added = 0, changed = 0, removed = 0) => ({ type, added, changed, removed });
const said = (entries, more = {}) => ({ count: 1, entries, links: 0, other: false, bytes: 0, pictures: [], ...more });
/** A moment on the computer's own clock, whatever zone the suite runs in. */
const at = (day, hour, minute, month = 11, year = 2026) => new Date(year, month, day, hour, minute).toISOString();
const NOW = new Date(2026, 11, 25, 20, 0); // a Friday

describe('what a case holds', () => {
  it('names the pictures, proofs and notes first and counts the rest', () => {
    expect(contentWords({ 'map-layer': 9, note: 4, media: 22, proof: 3 }))
      .toBe('22 pictures, 3 proofs, 4 notes and 9 map layers');
    expect(contentWords({ 'map-layer': 9, note: 4, media: 22, proof: 3, place: 12, claim: 2, library: 1 }))
      .toBe('22 pictures, 3 proofs, 4 notes, 12 places and 12 more things');
  });

  it('counts one, several and none', () => {
    expect(contentWords({ media: 1, library: 2, person: 2 })).toBe('1 picture, 2 people and 2 libraries');
    expect(contentWords({ media: 0 })).toBe('Nothing yet');
    expect(contentWords(null)).toBe('Nothing yet');
    expect(thingWords('person', 1)).toBe('1 person');
  });

  it('names a type the list does not know by its slug', () => {
    expect(thingWords('odd-thing', 2)).toBe('2 odd things');
  });
});

describe('what changed', () => {
  it('groups by what was done to it', () => {
    expect(changeWords(said([row('media', 2), row('note', 0, 1), row('proof', 0, 1)])))
      .toBe('2 pictures added, 1 note and 1 proof changed');
    expect(changeWords(said([row('place', 1, 0, 3)], { links: 1 }))).toBe('1 place added, 3 places deleted, 1 link changed');
  });

  it('stops naming kinds past a few', () => {
    const many = ['media', 'proof', 'note', 'place', 'person', 'claim', 'capture', 'library'].map((type) => row(type, 2));
    expect(changeWords(said(many), { most: 3 })).toBe('2 pictures, 2 proofs, 2 notes and 10 more added');
  });

  it('says something when only the case itself moved, and nothing when nothing did', () => {
    expect(changeWords(said([], { other: true }))).toBe('Tasks, folders or settings changed');
    expect(changeWords(said([]))).toBe('');
    expect(changeWords(null)).toBe('');
  });
});

describe('when and who', () => {
  it('gives the hour today, the day in the week and the date before', () => {
    expect(whenSaid(at(25, 9, 5), NOW)).toBe('09:05');
    expect(whenSaid(at(24, 23, 59), NOW)).toBe('Thursday 23:59');
    expect(whenSaid(at(19, 11, 20), NOW)).toBe('Saturday 11:20');
    expect(whenSaid(at(18, 11, 20), NOW)).toBe('18 December 11:20');
    expect(whenSaid(at(18, 11, 20), NOW, { short: true })).toBe('18 December');
    expect(whenSaid(at(2, 11, 20, 2, 2025), NOW)).toBe('2 March 2025');
    expect(whenSaid('', NOW)).toBe('');
  });

  it('tells a colleague from the analyst’s other computer and from nobody named', () => {
    expect(whoSaid({ by: 'Heron' }, 'Kestrel')).toBe('Heron');
    expect(whoSaid({ by: 'Kestrel' }, 'Kestrel')).toBe('your other computer');
    expect(whoSaid({ by: '' }, 'Kestrel')).toBe('another computer');
  });

  it('counts in words up to twelve', () => {
    expect([1, 2, 12, 13].map(numberWord)).toEqual(['one', 'two', 'twelve', '13']);
  });

  it('makes a sentence of what the server says', () => {
    expect(sentence('the folder /x is not there')).toBe('The folder /x is not there.');
    expect(sentence('Azimut 0.5.0 made it.')).toBe('Azimut 0.5.0 made it.');
    expect(sentence('')).toBe('');
  });
});

describe('a run', () => {
  const run = (stage, done, total, kind = 'save') => ({ kind, state: 'running', stage, done, total });

  it('says how far it is once it can', () => {
    expect(runWords(run('reading', 0, 0))).toBe('Saving');
    expect(runWords(run('sending', 43, 100))).toBe('Saving 43%');
    expect(runWords(run('checking', 0, 0))).toBe('Saving');
    expect(runWords(run('fetching', 999, 1000, 'get'))).toBe('Getting it 99%');
    expect(runShare(run('sending', 5, 0))).toBe(null);
  });

  it('names its step and the place', () => {
    const mb = 1024 * 1024;
    expect(stageWords(run('sending', 43 * mb, 412 * mb), 'Google Drive')).toBe('Sending 43 MB of 412 MB to Google Drive');
    expect(stageWords(run('sending', 0, 0), '')).toBe('Sending it');
    expect(stageWords(run('checking', 0, 0))).toBe('Checking that everything arrived');
  });

  it('reads the same when the save had arrived before and nothing had to go', () => {
    expect(savedWords({ files: 214, expected: 214, sent: 0 }, 'OneDrive')).toBe('All 214 files are in OneDrive, checked.');
  });

  it('counts the files saved against those expected', () => {
    expect(savedWords({ files: 214, expected: 214 }, 'Google Drive')).toBe('All 214 files are in Google Drive, checked.');
    expect(savedWords({ files: 212, expected: 214 }, 'k/c')).toMatch(/^212 of 214 files are in k\/c, checked\./);
  });

  it('puts a size on the press only when it says something', () => {
    expect(saveLabel(9 * 1024 * 1024)).toBe('Save 9 MB');
    expect(saveLabel(4000)).toBe('Save');
    expect(saveLabel(0)).toBe('Save');
  });
});

describe('a whole case', () => {
  it('says it goes once, and that videos weigh most when they do', () => {
    const gb = 1024 ** 3;
    expect(wholeWords({ bytes: 7 * gb, videos: 6 * gb })).toMatch(/^The whole case goes once, 6.* GB of it videos\. After that/);
    for (const light of [{ bytes: 7 * gb, videos: gb }, { bytes: 900, videos: 800 }, null]) {
      expect(wholeWords(light)).toBe('The whole case goes once. After that, a save only sends what changed.');
    }
  });
});

describe('a save of the list, and a trouble', () => {
  it('says what a save carried', () => {
    const mb = 1024 * 1024;
    expect(saveLine({ changes: null, sent: 412 * mb })).toBe('Everything, 412 MB');
    expect(saveLine({ changes: { count: 4 }, sent: 9 * mb })).toBe('4 changes, 9 MB');
    expect(saveLine({ changes: { count: 1 }, sent: 0 })).toBe('1 change');
  });

  it('knows what each trouble asks for', () => {
    const folder = { kind: 'folder' };
    // the words are the server's (`engine/saves/status.py`)
    expect(troubleAsks("this computer does not hold this case's key any more; give its password again", folder)).toBe('password');
    expect(troubleAsks('the folder /x is not there; plug its disk in, or choose where to save again', folder)).toBe('place');
    expect(troubleAsks('the folder /x cannot be read', folder)).toBe('again');
    expect(troubleAsks('that save is not there any more', folder)).toBe('again');
    const github = { kind: 'github' };
    expect(troubleAsks('GitHub refused the token for kestrel: it may be mistyped, expired or revoked', github)).toBe('token');
    expect(troubleAsks('Azimut holds no GitHub token for kestrel; paste one', github)).toBe('token');
    expect(troubleAsks('GitHub did not answer in time. Try again in a moment.', github)).toBe('again');
    expect(troubleAsks("GitHub's hourly limit for this token is used up: try again at 14:00.", github)).toBe('again');
  });

  it('is read in words the engine does say', () => {
    const engine = (name) => readFileSync(new URL(`../../../src/azimut/engine/${name}`, import.meta.url), 'utf8');
    for (const name of ['saving', 'status', 'joining']) expect(engine(`saves/${name}.py`)).toContain('give its password again');
    expect(engine('saves/stores.py')).toContain('the folder {self.root} is not there');
    expect(engine('saves/github.py')).toContain('GitHub refused the token for');
    expect(engine('saves/github.py')).toContain('Azimut holds no GitHub token for');
    expect(engine('githubpages.py')).toContain('hourly limit for this token');
  });
});

describe('a media', () => {
  it('is said as what it is', () => {
    expect(changeWords(said([row('media', 2), row('video', 1), row('audio', 0, 1)])))
      .toBe('2 pictures and 1 video added, 1 recording changed');
    expect(contentWords({ media: 22, video: 3, proof: 4 })).toBe('22 pictures, 3 videos and 4 proofs');
  });
});

describe('a place', () => {
  it('is somewhere files are in, a repository by its name', () => {
    expect([placeSaid('Google Drive'), placeSaid('kestrel/cases'), placeSaid('')]).toEqual(['in Google Drive', 'in kestrel/cases', '']);
    expect(savedWords({ files: 3, expected: 3 }, 'kestrel/cases')).toBe('All 3 files are in kestrel/cases, checked.');
  });
});

describe('the button', () => {
  const linked = {
    linked: true, place: { kind: 'folder', name: 'Google Drive' }, me: 'Kestrel', last: { at: at(24, 18, 42), mine: true },
    due: null, theirs: null, remind: false,
  };
  const heron = { by: 'Heron', at: at(25, 10, 5), readable: true, arrived: true, apart: false };
  const words = (state, more) => {
    const one = buttonWords(state, { now: NOW, ...more });
    return `${one.before}${one.lead}${one.text}`;
  };

  it('says nothing until the state is read', () => {
    expect(buttonWords(null)).toBe(null);
  });

  it('offers the first save, then says when the last one was', () => {
    expect(words({ linked: false, place: null })).toBe('Save online');
    expect(words({ linked: false, place: linked.place })).toBe('Save online');
    expect(words(linked)).toBe('Saved Thursday 18:42');
  });

  it('counts what waits, and says since when once a reminder is due', () => {
    const due = { count: 4 };
    expect(words({ ...linked, due })).toBe('4 to save');
    expect(words({ ...linked, due, remind: true, last: { at: at(21, 9, 0) } })).toBe('4 to save since Monday');
    expect(buttonWords({ ...linked, due }, { now: NOW }).face).toBe('due');
  });

  it('puts somebody else’s work before the analyst’s own', () => {
    expect(words({ ...linked, theirs: heron })).toBe('Heron saved 10:05');
    expect(words({ ...linked, theirs: { ...heron, by: '' } })).toBe('Another computer saved 10:05');
    expect(words({ ...linked, theirs: heron, due: { count: 3 } })).toBe('Save mine too');
    expect(words({ ...linked, theirs: { ...heron, apart: true } })).toBe('Put together with Heron');
  });

  it('never offers to put together what it cannot read yet', () => {
    const act = (theirs) => buttonWords({ ...linked, theirs: { ...heron, ...theirs } }, { now: NOW }).act;
    expect(act({})).toBe('get');
    expect(act({ arrived: false, apart: true })).toBe('arriving');
    expect(act({ readable: false, apart: true })).toBe('newer');
    expect(act({ apart: true })).toBe('join');
  });

  it('says the run first, whatever else is true', () => {
    const run = { kind: 'save', state: 'running', stage: 'sending', done: 1, total: 2 };
    expect(words({ ...linked, theirs: heron }, { run })).toBe('Saving 50%');
    expect(words(linked, { run: { ...run, state: 'done' } })).toBe('Saved Thursday 18:42');
  });
});
