import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

const get = vi.fn();
const put = vi.fn();
vi.mock('../api.js', () => ({ api: { get: (...a) => get(...a), put: (...a) => put(...a) } }));

const {
  SAVE_DELAY, adoptSaved, differing, editNote, flush, flushNotes, letNotesGo, noteReady, openCopy, openNote, releaseNote,
  REREAD_GATHER_MS, rereadOpenNotes, rereadOpenNotesSoon, resetOpenNotes, takeBack,
} = await import('./noteDoc.svelte.js');

/** A channel carrying each message to every other channel of the same name, as browser tabs do. */
function fakeChannels() {
  const open = new Set();
  return class {
    constructor(name) { this.name = name; this.onmessage = null; open.add(this); }
    postMessage(data) { for (const other of open) if (other !== this && other.name === this.name) other.onmessage?.({ data }); }
    close() { open.delete(this); }
  };
}

beforeEach(() => {
  vi.useFakeTimers();
  get.mockReset();
  put.mockReset();
  get.mockResolvedValue({ text: '# Old note\n\nWritten long ago.\n' });
  put.mockResolvedValue({ status: 'saved' });
});
afterEach(() => {
  resetOpenNotes();
  vi.useRealTimers();
});

describe('a note open in this tab', () => {
  it('is read from its route and never written for being opened', async () => {
    const doc = openNote('c1', null);
    await noteReady(doc);
    await vi.advanceTimersByTimeAsync(SAVE_DELAY * 3);
    expect(get).toHaveBeenCalledWith('/api/cases/c1/notes');
    expect(doc.text).toBe('# Old note\n\nWritten long ago.\n');
    expect(doc.saved).toBe(true);
    expect(put).not.toHaveBeenCalled();
    await releaseNote(doc);
    expect(put).not.toHaveBeenCalled();
  });

  it('is one copy, however many show it, and goes once the last lets it go', async () => {
    const first = openNote('c1', 'n1');
    const second = openNote('c1', 'n1');
    expect(second).toBe(first);
    await releaseNote(first);
    expect(openCopy('c1', 'n1')).toBe(first);
    await releaseNote(second);
    expect(openCopy('c1', 'n1')).toBeNull();
  });

  it('writes what is typed after a pause, and at once when flushed', async () => {
    const doc = openNote('c1', 'n1');
    await noteReady(doc);
    editNote(doc, 'one');
    editNote(doc, 'one two');
    expect(doc.saved).toBe(false);
    await vi.advanceTimersByTimeAsync(SAVE_DELAY + 10);
    expect(put).toHaveBeenCalledTimes(1);
    expect(put).toHaveBeenCalledWith('/api/cases/c1/notes/n1', { text: 'one two' });
    expect(doc.saved).toBe(true);

    editNote(doc, 'one two three');
    await flush(doc);
    expect(put).toHaveBeenLastCalledWith('/api/cases/c1/notes/n1', { text: 'one two three' });
  });

  it('says a write failed and keeps the text', async () => {
    put.mockRejectedValueOnce(new Error('disk full'));
    const doc = openNote('c1', 'n1');
    await noteReady(doc);
    editNote(doc, 'kept');
    await flush(doc);
    expect(doc.saveError).toBe('disk full');
    expect(doc.saved).toBe(false);
    expect(doc.text).toBe('kept');
  });

  it('shows text the server wrote without writing it again', async () => {
    const doc = openNote('c1', 'n1');
    await noteReady(doc);
    const revision = doc.revision;
    adoptSaved(doc, '- [x] ticked');
    expect(doc.text).toBe('- [x] ticked');
    expect(doc.revision).toBe(revision + 1);
    await vi.advanceTimersByTimeAsync(SAVE_DELAY * 2);
    expect(put).not.toHaveBeenCalled();
  });
});

describe('a program writing to the case', () => {
  it('shows the open note as it now is, and leaves one of another case alone', async () => {
    const doc = openNote('c1', 'n1');
    const other = openNote('c2', 'n1');
    await noteReady(doc);
    await noteReady(other);
    const revision = doc.revision;
    get.mockClear();
    get.mockResolvedValue({ text: 'written by a program' });
    await rereadOpenNotes('c1');
    expect(get.mock.calls).toEqual([['/api/cases/c1/notes/n1']]);
    expect(doc.text).toBe('written by a program');
    expect(doc.revision).toBe(revision + 1);
    expect(doc.saved).toBe(true);
    // the same text again moves nothing in the editor
    await rereadOpenNotes('c1');
    expect(doc.revision).toBe(revision + 1);
    expect(put).not.toHaveBeenCalled();
  });

  it('never takes back what is being typed, before the read or during it', async () => {
    const doc = openNote('c1', 'n1');
    await noteReady(doc);
    editNote(doc, 'typed');
    get.mockClear();
    await rereadOpenNotes('c1');
    expect(get).not.toHaveBeenCalled();
    await flush(doc);

    let answer;
    get.mockReturnValue(new Promise((resolve) => { answer = resolve; }));
    const reading = rereadOpenNotes('c1');
    editNote(doc, 'typed meanwhile');
    answer({ text: 'older' });
    await reading;
    expect(doc.text).toBe('typed meanwhile');
  });

  it('is read at the first of a burst and once at its end, and the last answer asked for is the one shown', async () => {
    const doc = openNote('c1', 'n1');
    await noteReady(doc);
    get.mockClear();
    vi.useFakeTimers();
    try {
      get.mockResolvedValue({ text: 'after the burst' });
      for (let i = 0; i < 5; i += 1) {
        rereadOpenNotesSoon('c1');
        await vi.advanceTimersByTimeAsync(100);
      }
      expect(get).toHaveBeenCalledTimes(1);
      await vi.advanceTimersByTimeAsync(REREAD_GATHER_MS);
      expect(get).toHaveBeenCalledTimes(2);
      expect(doc.text).toBe('after the burst');
      // one write alone is read once
      rereadOpenNotesSoon('c1');
      await vi.advanceTimersByTimeAsync(REREAD_GATHER_MS * 2);
      expect(get).toHaveBeenCalledTimes(3);
    } finally {
      vi.useRealTimers();
    }

    const answers = [];
    get.mockImplementation(() => new Promise((resolve) => answers.push(resolve)));
    const both = [rereadOpenNotes('c1'), rereadOpenNotes('c1')];
    answers[1]({ text: 'newer' });
    answers[0]({ text: 'older' });
    await Promise.all(both);
    expect(doc.text).toBe('newer');

    // a task ticked from outside meanwhile is newer than a read asked for before it
    const late = rereadOpenNotes('c1');
    adoptSaved(doc, 'ticked');
    answers[2]({ text: 'not ticked' });
    await late;
    expect(doc.text).toBe('ticked');
  });

  it('keeps the note shown when it cannot be read', async () => {
    const doc = openNote('c1', 'n1');
    await noteReady(doc);
    get.mockRejectedValue(new Error('gone'));
    await rereadOpenNotes('c1');
    expect(doc.text).toBe('# Old note\n\nWritten long ago.\n');
    expect(doc.error).toBe('');
  });
});

describe('one note, one tab', () => {
  it('lets the note go read-only when another tab opens it, and takes it back', async () => {
    const Channel = fakeChannels();
    const here = openNote('c1', 'n1', { Channel });
    await noteReady(here);
    editNote(here, 'typed here');
    // another tab: the same note, opened through its own copy of this module
    const { docTabs } = await import('../oneTab.js');
    const other = docTabs('azimut:note-open', { Channel });
    other.hold('c1', 'n1');
    await vi.advanceTimersByTimeAsync(0);
    expect(put).toHaveBeenCalledWith('/api/cases/c1/notes/n1', { text: 'typed here' });
    expect(here.elsewhere).toBe(true);
    editNote(here, 'not taken');
    expect(here.text).toBe('typed here');

    get.mockResolvedValue({ text: 'written there' });
    await takeBack(here);
    expect(here.elsewhere).toBe(false);
    expect(here.text).toBe('written there');
    other.close();
  });
});

describe('two editors on one note', () => {
  it('replace only the stretch that differs', () => {
    expect(differing('same', 'same')).toBeNull();
    expect(differing('The mast is red.', 'The mast is dark red.')).toEqual({ from: 12, to: 12, insert: 'dark ' });
    expect(differing('abc', '')).toEqual({ from: 0, to: 3, insert: '' });
    expect(differing('aaa', 'aa')).toEqual({ from: 2, to: 3, insert: '' });
  });
});

describe('a case about to be read again whole', () => {
  it('writes what every note of it was waiting to', async () => {
    get.mockResolvedValue({ text: 'As found.' });
    put.mockResolvedValue({});
    const [one, other] = [openNote('c1', 'n1'), openNote('c2', 'n1')];
    await Promise.all([noteReady(one), noteReady(other)]);
    editNote(one, 'As found. Later.');
    editNote(other, 'Elsewhere.');
    put.mockClear();
    await flushNotes('c1');
    expect(put.mock.calls.map(([path]) => path)).toEqual(['/api/cases/c1/notes/n1']);
    expect(one.saved).toBe(true);
  });

  it('never writes an old note over the one that came in, and answers what was typed', async () => {
    get.mockResolvedValue({ text: 'As found.' });
    const [typed, still] = [openNote('c1', 'n1'), openNote('c1', 'n2')];
    await Promise.all([noteReady(typed), noteReady(still)]);
    editNote(typed, 'As found. Typed since.');
    put.mockClear();
    expect(letNotesGo('c1')).toEqual(['As found. Typed since.']);
    await Promise.all([releaseNote(typed), releaseNote(still)]);
    await vi.advanceTimersByTimeAsync(SAVE_DELAY * 2);
    expect(put).not.toHaveBeenCalled();
  });
});
