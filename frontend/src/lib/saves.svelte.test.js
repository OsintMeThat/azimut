// @vitest-environment happy-dom
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

const calls = [];
/** What each route answers: a value, a list used up one by one, or a function. */
const answers = {};
/** How long a followed run waits between two reads. */
let every = 0;
const answer = (name) => async (...args) => {
  calls.push([name, ...args]);
  const held = answers[name];
  const one = Array.isArray(held) ? (held.length > 1 ? held.shift() : held[0]) : held;
  const said = typeof one === 'function' ? await one(...args) : one;
  if (said instanceof Error) throw said;
  return said;
};
vi.mock('./savesApi.js', async () => {
  const { followRun } = await vi.importActual('./savesApi.js');
  return {
    followRun: (run, options) => followRun(run, { ...options, every }),
    readOnline: answer('read'), lookOnline: answer('look'), startSave: answer('save'), shareCase: answer('share'), cancelSave: answer('cancel'),
    getTheirs: answer('get'), openOlderSave: answer('older'),
  };
});
vi.mock('./api.js', () => ({ api: { get: answer('run') } }));
const askBeforeReplacing = vi.fn(async () => true);
const reopenCase = vi.fn(async () => true);
const toast = vi.fn();
const openCase = vi.fn(async () => true);
const refreshCaseList = vi.fn(async () => {});
vi.mock('./state.svelte.js', () => ({ askBeforeReplacing, openCase, refreshCaseList, reopenCase, toast }));
const notes = { flushNotes: vi.fn(async () => {}), letNotesGo: vi.fn(() => []) };
vi.mock('./notes/noteDoc.svelte.js', () => notes);
vi.mock('./trash.js', () => ({ formatSize: (bytes) => `${bytes} B` }));

const { dispatch } = await import('./events.js');
const { heldStamp, holdStamp } = await import('./caseStamp.js');
const {
  CHANGED_MS, FRONT_MS, GATHER_MS, QUIET_MS, WROTE_MS, closeJoin, getIt, joined, openJoin, openOlder, refreshSaves, saveNow, saves, showSavesOf,
  shareNow, stopRun, watchSaves,
} = await import('./saves.svelte.js');

const IDLE = { linked: true, last: { at: '2026-12-24T17:42:00Z' }, due: null, theirs: null, run: null };
const DUE = { ...IDLE, due: { count: 4 } };
const running = (more = {}) => ({ id: 'r1', kind: 'save', state: 'running', stage: 'sending', done: 1, total: 4, ...more });
const done = (more = {}) => running({ state: 'done', done: 4, result: { files: 3, expected: 3 }, ...more });
const reads = () => calls.filter(([name]) => name === 'read').length;
const flush = (ms = 0) => vi.advanceTimersByTimeAsync(ms);

let stop;
beforeEach(async () => {
  vi.useFakeTimers({ now: new Date('2026-12-25T10:00:00Z') });
  showSavesOf(null);
  calls.length = 0;
  every = 0;
  for (const mock of [askBeforeReplacing, reopenCase, toast, notes.flushNotes, notes.letNotesGo]) mock.mockClear();
  holdStamp('c1', '');
  askBeforeReplacing.mockResolvedValue(true);
  Object.assign(answers, { read: DUE, look: IDLE, save: running(), run: done(), cancel: running(), get: running({ kind: 'get' }) });
  stop = watchSaves();
});
afterEach(async () => {
  stop();
  showSavesOf(null);
  await flush(50);
  vi.useRealTimers();
});

describe('when it is read', () => {
  it('reads the case as it opens, saying so, and holds nothing for none', async () => {
    showSavesOf('c1');
    expect(saves.state).toBe(null);
    await flush();
    expect(calls).toEqual([['read', 'c1', { opened: true }]]);
    expect(saves.state.due.count).toBe(4);
    showSavesOf(null);
    expect(saves.state).toBe(null);
  });

  it('stops saying Saved soon after the page writes in the case, and leaves the count to the quiet read', async () => {
    answers.read = [IDLE, DUE];
    showSavesOf('c1');
    await flush(CHANGED_MS);
    dispatch({ type: 'wrote', case_id: 'c2' });
    for (let k = 0; k < 4; k++) dispatch({ type: 'wrote', case_id: 'c1' });
    await flush(WROTE_MS - 1);
    expect(reads()).toBe(1);
    await flush(1);
    expect(reads()).toBe(2);
    expect(saves.state.due.count).toBe(4);
    dispatch({ type: 'wrote', case_id: 'c1' });
    await flush(CHANGED_MS * 2);
    expect(reads()).toBe(2);
  });

  it('does not read again and again for writes that change nothing', async () => {
    answers.read = IDLE;
    showSavesOf('c1');
    await flush(FRONT_MS / 5); // a moment after the case was read, as after a save
    dispatch({ type: 'wrote', case_id: 'c1' });
    await flush(WROTE_MS);
    expect(reads()).toBe(2);
    for (let k = 0; k < 8; k++) {
      dispatch({ type: 'wrote', case_id: 'c1' });
      await flush(1000);
    }
    expect(reads()).toBe(2);
    await flush(CHANGED_MS);
    expect(reads()).toBe(3);
  });

  it('makes one read of a burst of nudges, and none of another case’s', async () => {
    showSavesOf('c1');
    await flush();
    for (let k = 0; k < 5; k++) dispatch({ type: 'online', case_id: 'c1' });
    dispatch({ type: 'online', case_id: 'c2' });
    expect(reads()).toBe(1);
    await flush(GATHER_MS);
    expect(reads()).toBe(2);
    dispatch({ type: 'online', case_id: 'c2' });
    await flush(GATHER_MS);
    expect(reads()).toBe(2);
  });

  it('holds back the reads of a program that keeps writing', async () => {
    showSavesOf('c1');
    await flush();
    for (let k = 0; k < 10; k++) {
      dispatch({ type: 'changed', case_id: 'c1' });
      await flush(1000);
    }
    expect(reads()).toBe(1);
    await flush(CHANGED_MS - 10_000);
    expect(reads()).toBe(2);
  });

  it('reads quietly every two minutes in sight, and never out of it', async () => {
    showSavesOf('c1');
    await flush();
    await flush(QUIET_MS - 1);
    expect(reads()).toBe(1);
    await flush(10_000);
    expect(reads()).toBe(2);
    const hidden = vi.spyOn(document, 'visibilityState', 'get').mockReturnValue('hidden');
    await flush(QUIET_MS * 2);
    expect(reads()).toBe(2);
    hidden.mockRestore();
    document.dispatchEvent(new Event('visibilitychange'));
    await flush();
    expect(reads()).toBe(3);
  });

  it('takes two comings back in a moment as one', async () => {
    showSavesOf('c1');
    await flush();
    window.dispatchEvent(new Event('focus'));
    await flush();
    expect(reads()).toBe(1);
    await flush(FRONT_MS);
    window.dispatchEvent(new Event('focus'));
    document.dispatchEvent(new Event('visibilitychange'));
    await flush();
    expect(reads()).toBe(2);
  });

  it('reads once more for what was asked while a read was going', async () => {
    let let_go;
    answers.read = [() => new Promise((resolve) => (let_go = () => resolve(DUE))), IDLE];
    showSavesOf('c1');
    const one = refreshSaves();
    const two = refreshSaves();
    expect(reads()).toBe(1);
    let_go();
    await flush();
    expect(reads()).toBe(2);
    expect((await one).due).toBe(null);
    expect(await two).toEqual(await one);
  });

  it('asks the place only on a press', async () => {
    showSavesOf('c1');
    await flush();
    const asked = refreshSaves({ look: true });
    expect(saves.looking).toBe(true);
    await asked;
    expect(saves.looking).toBe(false);
    expect(calls.at(-1)).toEqual(['look', 'c1']);
  });

  it('drops the answer about a case that was left, and says when a read failed', async () => {
    answers.read = [new Error('the disk is asleep'), DUE];
    showSavesOf('c1');
    await flush();
    expect(saves.failed).toBe('the disk is asleep');
    let late;
    answers.read = [() => new Promise((resolve) => (late = resolve)), IDLE];
    const read = refreshSaves();
    showSavesOf('c2');
    late(DUE);
    await flush();
    expect(await read).toBe(null);
    expect(saves.state.due).toBe(null);
  });
});

describe('a save', () => {
  it('is followed to its end, then the state is read again', async () => {
    showSavesOf('c1');
    await flush();
    answers.run = [running({ done: 2 }), done()];
    answers.read = IDLE;
    const saving = saveNow('a password');
    await flush(5);
    expect(calls.find(([name]) => name === 'save')).toEqual(['save', 'c1', 'a password', null]);
    const ended = await saving;
    expect(ended.state).toBe('done');
    expect(saves.ended.result.files).toBe(3);
    expect(saves.run).toBe(null);
    expect(saves.state.due).toBe(null);
    expect(reads()).toBe(2);
  });

  it('is taken up again after a reload, with nothing read while it goes', async () => {
    let end = false;
    every = 1000; // four minutes go by here
    answers.read = [{ linked: true, last: null, due: null, theirs: null, run: running() }, IDLE];
    answers.run = () => (end ? done() : running({ done: 3 }));
    showSavesOf('c1');
    await flush(every);
    expect(saves.run.done).toBe(3);
    await flush(QUIET_MS * 2);
    dispatch({ type: 'online', case_id: 'c1' });
    window.dispatchEvent(new Event('focus'));
    await flush(GATHER_MS);
    expect(reads()).toBe(1);
    end = true;
    await flush(every);
    expect(saves.run).toBe(null);
    expect(saves.ended.state).toBe('done');
    expect(saves.state.last.at).toBe(IDLE.last.at);
  });

  it('keeps what was known while the server counts nothing', async () => {
    showSavesOf('c1');
    await flush();
    answers.run = running();
    answers.read = { linked: true, last: null, due: null, theirs: null, run: running() };
    void refreshSaves();
    await flush(5);
    expect(saves.state.due.count).toBe(4);
    expect(saves.run.id).toBe('r1');
    answers.run = done();
    answers.read = IDLE;
    await flush(5);
    expect(saves.run).toBe(null);
  });

  it('says a failure in a toast only when the panel is closed', async () => {
    showSavesOf('c1');
    await flush();
    answers.run = done({ state: 'failed', error: 'the folder is not there' });
    await Promise.all([saveNow(), flush(5)]);
    expect(toast.mock.calls[0][0]).toBe('Not saved. The folder is not there.');
    toast.mock.calls[0][3].onClick();
    expect(saves.panelOpen).toBe(true);
    toast.mockClear();
    answers.save = running({ id: 'r2' });
    answers.run = done({ id: 'r2', state: 'failed', error: 'the folder is not there' });
    await Promise.all([saveNow(), flush(5)]);
    expect(saves.ended.error).toBe('the folder is not there');
    expect(toast).not.toHaveBeenCalled();
  });

  it('goes on alone when another case opens, and says nothing of it there', async () => {
    showSavesOf('c1');
    await flush();
    answers.run = running();
    const saving = saveNow();
    await flush(5);
    showSavesOf('c2');
    await flush(5);
    await saving;
    expect(saves.run).toBe(null);
    expect(saves.ended).toBe(null);
    expect(saves.caseId).toBe('c2');
  });

  it('reads the state again when its run is not known any more', async () => {
    showSavesOf('c1');
    await flush();
    answers.run = new Error('that run is not known any more');
    answers.read = IDLE;
    await Promise.all([saveNow(), flush(5)]);
    expect(saves.run).toBe(null);
    expect(saves.state.due).toBe(null);
  });

  it('goes elsewhere for this case alone, at its first save or shared later', async () => {
    showSavesOf('c1');
    await flush();
    const there = { kind: 'github', repo: 'desk/quay-7' };
    await Promise.all([saveNow('a password', there), flush(5)]);
    expect(calls.find(([name]) => name === 'save')).toEqual(['save', 'c1', 'a password', there]);
    answers.share = running({ id: 'r3', kind: 'share' });
    answers.run = done({ id: 'r3', kind: 'share', state: 'failed', error: 'the token may not do that' });
    toast.mockClear();
    await Promise.all([shareNow(there, 'for the desk'), flush(5)]);
    expect(calls.find(([name]) => name === 'share')).toEqual(['share', 'c1', there, 'for the desk']);
    expect(toast.mock.calls[0][0]).toBe('Not shared. The token may not do that.');
  });

  it('stops on a press, and lets a refusal reach the panel', async () => {
    showSavesOf('c1');
    await flush();
    await stopRun();
    expect(calls.some(([name]) => name === 'cancel')).toBe(false);
    answers.save = new Error('a save of this case is already running');
    await expect(saveNow()).rejects.toThrow('already running');
  });
});

describe('somebody else’s save', () => {
  it('asks about unsaved work, brings it in, and opens the case afresh', async () => {
    showSavesOf('c1');
    await flush();
    answers.run = done({ kind: 'get', result: { applied: true } });
    answers.read = IDLE;
    const [ended] = await Promise.all([getIt(), flush(5)]);
    expect(ended.state).toBe('done');
    expect(askBeforeReplacing).toHaveBeenCalledTimes(1);
    expect(reopenCase).toHaveBeenCalledTimes(1);
  });

  it('brings nothing when the analyst keeps editing, nor opens the case afresh when it failed', async () => {
    showSavesOf('c1');
    await flush();
    askBeforeReplacing.mockResolvedValueOnce(false);
    expect(await getIt()).toBe(null);
    expect(calls.some(([name]) => name === 'get')).toBe(false);
    answers.run = done({ kind: 'get', state: 'failed', error: 'no' });
    await Promise.all([getIt(), flush(5)]);
    expect(reopenCase).not.toHaveBeenCalled();
  });

  it('writes what a note was waiting to, and has nothing edited until the case is there again', async () => {
    showSavesOf('c1');
    await flush();
    answers.run = done({ kind: 'get' });
    let during;
    reopenCase.mockImplementationOnce(async () => (during = saves.taking));
    notes.flushNotes.mockImplementationOnce(async () => expect(calls.some(([name]) => name === 'get')).toBe(false));
    await Promise.all([getIt(), flush(5)]);
    expect(notes.flushNotes).toHaveBeenCalledWith('c1');
    expect([during, saves.taking]).toEqual([true, false]);

    answers.get = new Error('a save of this case is already running');
    await expect(getIt()).rejects.toThrow('already running');
    expect(saves.taking).toBe(false);
  });

  it('lets go of the case it was bringing a save into when another opens', async () => {
    showSavesOf('c1');
    await flush();
    answers.run = running({ kind: 'get' });
    const going = getIt();
    await flush(5);
    expect(saves.taking).toBe(true);
    showSavesOf('c2');
    expect(saves.taking).toBe(false);
    answers.run = done({ kind: 'get' });
    await Promise.all([going, flush(50)]);
    expect(reopenCase).not.toHaveBeenCalled();
  });

  it('gives back the words a note never wrote rather than put the old note over the new one', async () => {
    showSavesOf('c1');
    await flush();
    answers.run = done({ kind: 'get' });
    notes.letNotesGo.mockReturnValueOnce(['The tide had turned.']);
    await Promise.all([getIt(), flush(5)]);
    const [said, , , action] = toast.mock.calls.at(-1);
    expect(said).toMatch(/just typed in a note/);
    expect(action.label).toBe('Copy it');
  });

  it('does not take the case’s short absence for a close', async () => {
    showSavesOf('c1');
    await flush();
    saves.panelOpen = true;
    answers.run = done({ kind: 'get' });
    reopenCase.mockImplementationOnce(async () => {
      showSavesOf(null);
      return true;
    });
    await Promise.all([getIt(), flush(5)]);
    expect(saves.caseId).toBe('c1');
    expect(saves.panelOpen).toBe(true);
  });

  it('opens the window that puts both together once unsaved work is settled', async () => {
    showSavesOf('c1');
    await flush();
    askBeforeReplacing.mockResolvedValueOnce(false);
    await openJoin();
    expect(saves.joinOpen).toBe(false);
    await openJoin();
    expect(saves.joinOpen).toBe(true);
    await joined();
    expect(reopenCase).toHaveBeenCalledTimes(1);
    closeJoin();
    expect(saves.joinOpen).toBe(false);
  });
});

describe('a save another window brought in', () => {
  const replaced = (stamp = heldStamp('c1')) => dispatch({ type: 'replaced', case_id: 'c1', stamp });

  it('reads the case again, once', async () => {
    showSavesOf('c1');
    await flush();
    dispatch({ type: 'replaced', case_id: 'c2', stamp: 'none' });
    replaced('an older one');
    await flush();
    expect(reopenCase).not.toHaveBeenCalled();
    replaced();
    replaced();
    await flush();
    expect(reopenCase).toHaveBeenCalledTimes(1);
    expect(askBeforeReplacing).toHaveBeenCalledTimes(1);
  });

  it('asks about unsaved work, and does not ask again once it is kept', async () => {
    showSavesOf('c1');
    await flush();
    askBeforeReplacing.mockResolvedValueOnce(false);
    replaced();
    await flush();
    replaced();
    await flush();
    expect(askBeforeReplacing).toHaveBeenCalledTimes(1);
    expect(reopenCase).not.toHaveBeenCalled();
    showSavesOf(null);
    showSavesOf('c1');
    replaced();
    await flush();
    expect(reopenCase).toHaveBeenCalledTimes(1);
  });

  it('is left to the window that brings it in while that is this one', async () => {
    showSavesOf('c1');
    await flush();
    await openJoin();
    replaced();
    await flush();
    expect(reopenCase).not.toHaveBeenCalled();
    closeJoin();
  });
});

describe('an older save opened beside the case', () => {
  const beside = { kind: 'bring', case_id: null, result: { case_id: 'c9', name: 'Saltmere (2026-12-24 18.42)' } };

  it('follows it, reads the list of cases again and offers to open it', async () => {
    showSavesOf('c1');
    await flush();
    Object.assign(answers, { older: running({ kind: 'bring' }), run: done(beside) });
    const going = openOlder('s4');
    await flush();
    expect(saves.run).toBe(null); // it is not the case's own run: saving stays possible
    await flush(50);
    await going;
    expect(calls).toContainEqual(['older', 'c1', 's4']);
    expect(refreshCaseList).toHaveBeenCalled();
    const [said, , , press] = toast.mock.calls.at(-1);
    expect(said).toBe('“Saltmere (2026-12-24 18.42)” is beside this case');
    press.onClick();
    expect(openCase).toHaveBeenCalledWith('c9');
    expect(saves.opening).toBe(null);
  });

  it('says why it could not, and can be asked again', async () => {
    showSavesOf('c1');
    await flush();
    Object.assign(answers, { older: running({ kind: 'bring' }), run: done({ state: 'failed', error: 'the disk is full' }) });
    const said = expect(openOlder('s4')).rejects.toThrow('the disk is full');
    expect(saves.opening).toMatchObject({ save: 's4' });
    await flush(50);
    await said;
    expect(saves.opening).toBe(null);
    expect(toast).not.toHaveBeenCalled();
  });
});
