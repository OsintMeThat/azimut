// @vitest-environment happy-dom
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { flushSync, mount, unmount } from 'svelte';

/** What the server says of the case, and what each route was asked. */
let state;
let running;
const history = [];
const calls = [];
const route = (name, answer) => vi.fn(async (...args) => {
  calls.push([name, ...args]);
  const said = answer(...args);
  if (said instanceof Error) throw said;
  return said;
});
const started = (kind) => () => (running = { id: 'r1', kind, case_id: 'c1', state: 'running', stage: 'sending', done: 1e8, total: 4e8, error: '', result: null });
let saveAnswer = started('save');
vi.mock('../../lib/savesApi.js', () => ({
  readOnline: route('read', () => state), lookOnline: route('look', () => state),
  startSave: route('save', (...args) => saveAnswer(...args)), cancelSave: route('cancel', () => running),
  getTheirs: route('get', started('get')), openOlderSave: route('open', () => ({ ...running, kind: 'bring' })),
  readSaves: route('history', () => ({ saves: history })), changeSavePassword: route('password', () => ({})),
  watchSaves: route('watch', () => ({})), moveSavePlace: route('move', () => ({})), stopSaving: route('stop', () => ({})),
  readPlaces: route('places', () => ({ places: [], chosen: null, me: '', remind: 3, github: { repo: '', tokens: [{ owner: 'desk', hint: '…5678' }] } })),
  choosePlace: route('choose', () => ({})), setSavePreferences: route('prefs', () => ({})), setSaveToken: route('token', () => ({})),
  checkPlace: route('check', ({ repo }) => ({ place: { kind: 'github', repo, name: repo, where: repo }, sentence: '', tokens: [] })),
  shareCase: route('share', started('share')), readContents: route('contents', () => ({ entries: { media: 22 }, bytes: 432e6, videos: 400e6 })),
  // a run is followed for as long as the test holds it
  followRun: async (run, { step }) => {
    step(run);
    return new Promise((resolve) => (finish = (more) => { step({ ...run, ...more }); resolve({ ...run, ...more }); }));
  },
}));
let finish;
const media = [1, 2, 3, 4, 5, 6].map((k) => ({ thumbnail: `media/.thumbs/${k}.jpg` }));
vi.mock('../../lib/api.js', () => ({
  api: {
    get: vi.fn(async (path) => (path.includes('/media/page') ? { items: [{ thumbnail: null }, ...media] } : path === '/api/cases' ? [] : { id: 'c1' })),
    post: vi.fn(async () => ({})), put: vi.fn(async () => ({})),
  },
}));
const { caseState, uiState } = await import('../../lib/state.svelte.js');
const { saves, showSavesOf } = await import('../../lib/saves.svelte.js');
const { holdsUnsaved } = await import('../../lib/backButton.js');
const { default: SaveButton } = await import('./SaveButton.svelte');

const ago = (hours) => new Date(Date.now() - hours * 3600e3).toISOString();
const PLACE = { kind: 'folder', path: '/home/you/OneDrive/Azimut cases', name: 'OneDrive', where: '/home/you/OneDrive/Azimut cases' };
const GITHUB = { kind: 'github', repo: 'kestrel/azimut-cases', name: 'kestrel/azimut-cases', where: 'kestrel/azimut-cases' };
const row = (type, added = 0, changed = 0) => ({ type, added, changed, removed: 0 });
const DUE = { count: 4, entries: [row('media', 2), row('proof', 0, 1), row('note', 0, 1)], links: 0, other: false, bytes: 9.4e6, pictures: ['media/.thumbs/1.jpg', 'media/.thumbs/2.jpg'] };
const NEW = { linked: false, place: PLACE, me: 'Kestrel', run: null, last: null, due: null, theirs: null, error: '', watch: false, remind: false, together: false, contents: { entries: { media: 22, proof: 3, note: 4 }, bytes: 432e6, videos: 400e6 } };
const SAVED = { ...NEW, linked: true, last: { id: 'a', at: ago(0.01), by: 'Kestrel', mine: true }, contents: null };
const HERON = { id: 't', at: ago(0.01), by: 'Heron', mine: false, azimut: '0.4.0', readable: true, arrived: true, parents: ['a'], changes: { ...DUE, entries: [row('media', 3)], pictures: ['data:image/jpeg;base64,AAAA'] }, saves: 1, apart: false };

let live;
let stopHolding;
async function settle() {
  for (let i = 0; i < 24; i++) await Promise.resolve();
  flushSync();
}
async function show(said, { open = true } = {}) {
  state = said;
  live = mount(SaveButton, { target: document.body });
  flushSync();
  await settle();
  if (open) {
    button()?.click();
    await settle();
  }
}
const $ = (selector) => document.querySelector(selector);
const button = () => $('.save');
const panel = () => $('.panel');
const words = (node) => node?.textContent.replace(/\s+/g, ' ').trim();
const press = (label) => [...(panel()?.querySelectorAll('button') ?? [])].find((one) => words(one) === label);
async function type(input, value) {
  input.value = value;
  input.dispatchEvent(new Event('input', { bubbles: true }));
  await settle();
}
const submit = async () => {
  panel().querySelector('form').dispatchEvent(new Event('submit', { bubbles: true, cancelable: true }));
  await settle();
};
/** A place for this case alone, picked in the panel. */
async function place(repo) {
  await type(panel().querySelector('form .input'), repo);
  press('Use this place').click();
  await settle();
}
const asked = (name) => calls.filter(([one]) => one === name);

beforeEach(() => {
  calls.length = 0;
  history.length = 0;
  saveAnswer = started('save');
  finish = null;
  caseState.current = { id: 'c1', name: 'Saltmere' };
  uiState.tool = 'media';
});
afterEach(async () => {
  finish?.({ state: 'cancelled' });
  if (live) unmount(live);
  stopHolding?.();
  stopHolding = null;
  showSavesOf(null);
  await settle();
  document.body.innerHTML = '';
});

describe('the button beside the case', () => {
  it('says how the case stands, and its title what a press does', async () => {
    await show({ ...SAVED, due: DUE }, { open: false });
    expect(words(button())).toBe('4 to save');
    expect(button().title).toBe('See what changed since the last save');
    expect(button().getAttribute('aria-expanded')).toBe('false');
    expect(panel()).toBeNull();
  });

  it('is not there for a scratch session, nor with no case open', async () => {
    caseState.current = { id: 's1', scratch: true };
    await show(NEW, { open: false });
    expect(button()).toBeNull();
    expect(asked('read')).toEqual([]);
    caseState.current = null;
    await settle();
    expect(button()).toBeNull();
  });

  it('shows how far a save is, with a line, and follows one that was going before the page was read', async () => {
    await show({ ...SAVED, run: started('save')() }, { open: false });
    expect(words(button())).toBe('Saving 25%');
    expect($('[role="progressbar"]').getAttribute('aria-valuenow')).toBe('25');
    state = SAVED;
    finish({ state: 'done', result: { files: 9, expected: 9 } });
    await settle();
    expect(words(button())).toMatch(/^Saved /);
    expect($('[role="progressbar"]')).toBeNull();
  });

  it('opens the panel, which Escape closes, giving the focus back', async () => {
    await show(SAVED);
    expect(panel().getAttribute('role')).toBe('dialog');
    window.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape' }));
    await settle();
    expect(panel()).toBeNull();
    expect(document.activeElement).toBe(button());
  });
});

describe('the first save', () => {
  it('says what goes, what stays and where, and waits for the password typed twice', async () => {
    await show(NEW);
    expect(words(panel())).toContain('22 pictures, 3 proofs and 4 notes, with every link.');
    expect(words(panel())).toContain('Exports, the Trash and Scout’s files stay on this computer.');
    expect(words(panel())).toContain('The whole case goes once, 381 MB of it videos. After that, a save only sends what changed.');
    expect(words(panel())).toContain('Without it nobody can open the save, not even you.');
    expect(panel().querySelectorAll('img')).toHaveLength(5);
    const send = press('Save 412 MB');
    const [first, again] = panel().querySelectorAll('input[type="password"]');
    await type(first, 'long enough');
    expect(send.disabled).toBe(true);
    await type(again, 'long enougx');
    again.dispatchEvent(new Event('blur'));
    await settle();
    expect($('.said').textContent).toBe('The two are not the same.');
    await type(again, 'long enough');
    expect(send.disabled).toBe(false);
    panel().querySelector('form').dispatchEvent(new Event('submit', { bubbles: true, cancelable: true }));
    await settle();
    expect(asked('save')).toEqual([['save', 'c1', 'long enough', null]]);
    expect(words(panel())).toContain('Sending 95 MB of 381 MB to OneDrive');
  });

  it('can go elsewhere for this case alone', async () => {
    await show({ ...NEW, place: GITHUB });
    press('kestrel/azimut-cases').click();
    await settle();
    expect(words(panel())).toContain('This one alone: the others still go to kestrel/azimut-cases.');
    await place('desk/quay-7');
    expect(asked('choose')).toEqual([]);
    expect(words(panel().querySelector('.to'))).toBe('To desk/quay-7');
    for (const field of panel().querySelectorAll('input[type="password"]')) await type(field, 'long enough');
    await submit();
    expect(asked('save')).toEqual([['save', 'c1', 'long enough', { kind: 'github', repo: 'desk/quay-7', name: 'desk/quay-7', where: 'desk/quay-7' }]]);
  });

  it('takes a password typed once when it is shown, and never a short one', async () => {
    await show(NEW);
    const eye = $('[aria-label="Show the password"]');
    eye.click();
    await settle();
    expect(eye.getAttribute('aria-pressed')).toBe('true');
    const field = panel().querySelector('input');
    expect([field.type, panel().querySelectorAll('input').length]).toEqual(['text', 1]);
    await type(field, 'short');
    expect(press('Save 412 MB').disabled).toBe(true);
    await type(field, 'long enough');
    expect(press('Save 412 MB').disabled).toBe(false);
  });

  it('asks where cases go first when nowhere is chosen', async () => {
    await show({ ...NEW, place: null });
    expect(words(panel().querySelector('h3'))).toBe('Where should your cases be saved?');
    expect(asked('places')).toHaveLength(1);
    expect(panel().querySelector('input[type="password"][autocomplete="new-password"][maxlength="1024"]')).toBeNull();
  });

  it('says the work an open tool has not filed stays out', async () => {
    stopHolding = holdsUnsaved('note', () => true);
    await show(NEW);
    expect(words(panel())).toContain('Work an open tool has not saved yet stays out.');
  });
});

describe('the next saves', () => {
  it('say since when and what changed, and send it at one press', async () => {
    await show({ ...SAVED, due: DUE });
    expect(words(panel())).toContain('2 pictures added, 1 proof and 1 note changed.');
    expect(panel().querySelectorAll('img')).toHaveLength(2);
    press('Save 9 MB').click();
    await settle();
    expect(asked('save')).toEqual([['save', 'c1', null, null]]);
    press('Stop').click();
    await settle();
    expect(asked('cancel')).toHaveLength(1);
    state = { ...SAVED, due: DUE };
    finish({ state: 'cancelled' });
    await settle();
    expect(words(panel())).toContain('Stopped. What went already serves the next save.');
  });

  it('count every file once done, a save whose answer was lost included', async () => {
    await show({ ...SAVED, due: DUE });
    press('Save 9 MB').click();
    await settle();
    state = SAVED;
    finish({ state: 'done', result: { files: 214, expected: 214, sent: 0 } });
    await settle();
    expect(words(panel().querySelector('h3'))).toBe('Saved');
    expect(words(panel())).toContain('All 214 files are in OneDrive, checked.');
  });

  it('say what went wrong, and why one could not start', async () => {
    await show({ ...SAVED, due: DUE });
    press('Save 9 MB').click();
    await settle();
    state = { ...SAVED, due: DUE };
    finish({ state: 'failed', error: 'there is not enough room left in OneDrive' });
    await settle();
    expect($('[role="alert"]').textContent).toBe('It was not saved. There is not enough room left in OneDrive.');
    saveAnswer = () => new Error('another save is going');
    press('Save 9 MB').click();
    await settle();
    expect($('[role="alert"]').textContent).toBe('Another save is going.');
  });
});

describe('somebody else’s save', () => {
  it('is got at one press, once the work an open tool holds was asked about', async () => {
    await show({ ...SAVED, theirs: HERON });
    expect(words(button())).toMatch(/^Heron saved /);
    expect(words(panel())).toContain('3 pictures added.');
    press('Get it').click();
    await settle();
    expect(asked('get')).toEqual([['get', 'c1']]);
  });

  it('waits for this computer’s own to go beside it first, then for both to be put together', async () => {
    await show({ ...SAVED, due: DUE, theirs: { ...HERON, apart: true } });
    expect(words(panel())).toContain('Yours goes beside it. Nothing is replaced.');
    expect(press('Save mine too')).toBeTruthy();
    expect(press('Get it')).toBeUndefined();
    unmount(live);
    showSavesOf(null);
    document.body.innerHTML = '';
    await show({ ...SAVED, theirs: { ...HERON, apart: true } });
    press('Put together').click();
    await settle();
    expect(saves.joinOpen).toBe(true);
    expect(panel()).toBeNull();
  });

  it('names the newer Azimut it takes, and the way to it', async () => {
    await show({ ...SAVED, theirs: { ...HERON, readable: false, azimut: '0.9.0' } });
    expect(words(panel())).toContain('Made with Azimut 0.9.0');
    press('Update Azimut').click();
    await settle();
    expect([uiState.tool, uiState.settingsTab]).toEqual(['settings', 'system']);
    expect(panel()).toBeNull();
  });

  it('is looked at again while it arrives', async () => {
    await show({ ...SAVED, theirs: { ...HERON, arrived: false } });
    expect(words(panel())).toContain('Heron’s save is still arriving');
    press('Look again').click();
    await settle();
    expect(asked('look')).toHaveLength(1);
  });
});

describe('a trouble with the place', () => {
  const error = 'the folder /home/you/OneDrive/Azimut cases is not there; plug its disk in, or choose where to save again';

  it('puts choosing it again in place of saving', async () => {
    await show({ ...SAVED, due: DUE, error });
    expect(press('Save 9 MB')).toBeUndefined();
    press('Choose it again').click();
    await settle();
    expect(words(panel())).toContain('Where are its saves now?');
    press('Back').click();
    await settle();
    expect(press('Choose it again')).toBeTruthy();
  });

  it('takes a token where it is missing, and asks for a password this computer lost', async () => {
    await show({ ...SAVED, place: GITHUB, due: DUE, error: 'GitHub refused the token for kestrel: it may be mistyped' });
    expect(press('Save 9 MB')).toBeUndefined();
    press('Paste a token').click();
    await settle();
    expect(words(panel())).toContain('Token for kestrel');
    await type(panel().querySelector('input'), ' github_pat_new ');
    state = { ...SAVED, place: GITHUB, due: DUE };
    await submit();
    expect(asked('check')).toEqual([['check', { kind: 'github', repo: 'kestrel/azimut-cases', token: 'github_pat_new' }]]);
    expect(asked('look')).toHaveLength(1);
    expect(press('Save 9 MB')).toBeTruthy();
    // and for one that a save itself found out about
    saveAnswer = () => new Error('Azimut holds no GitHub token for kestrel; paste one');
    press('Save 9 MB').click();
    await settle();
    expect(press('Paste a token')).toBeTruthy();
    saveAnswer = started('save');
    calls.length = 0;
    unmount(live);
    showSavesOf(null);
    document.body.innerHTML = '';
    await show({ ...SAVED, due: DUE, error: "this computer does not hold this case's key any more; give its password again" });
    expect(panel().querySelectorAll('input')).toHaveLength(1);
    await type(panel().querySelector('input'), 'long enough');
    panel().querySelector('form').dispatchEvent(new Event('submit', { bubbles: true, cancelable: true }));
    await settle();
    expect(asked('save')).toEqual([['save', 'c1', 'long enough', null]]);
  });
});

describe('the saves there are', () => {
  beforeEach(() => {
    const one = { mine: true, by: 'Kestrel', azimut: '0.4.0', readable: true, arrived: true, here: false, sent: 9.4e6, changes: { count: 4 }, pictures: [] };
    history.push({ ...one, id: 'a', at: ago(0.01), here: true }, { ...one, id: 'b', at: ago(30), by: 'Heron', mine: false },
      { ...one, id: 'c', at: ago(60), readable: false, azimut: '0.9.0' }, { ...one, id: 'd', at: ago(90), changes: null, sent: 432e6 });
  });

  it('stand under a case all saved, each to be opened beside it but the one it stands on', async () => {
    await show(SAVED);
    const rows = [...panel().querySelectorAll('.past li')];
    expect(rows.map((one) => Boolean(one.querySelector('button')))).toEqual([false, true, false, true]);
    expect(words(rows[1])).toMatch(/^Heron, .* 4 changes, 9 MB Open beside$/);
    expect(words(rows[2])).toContain('Made with Azimut 0.9.0');
    expect(words(rows[3])).toContain('Everything, 412 MB');
    rows[1].querySelector('button').click();
    await settle();
    expect(asked('open')).toEqual([['open', 'c1', 'b']]);
  });

  it('are asked of GitHub at a press alone', async () => {
    await show({ ...SAVED, place: GITHUB });
    expect(asked('history')).toEqual([]);
    expect(asked('look')).toEqual([]);
    press('Older saves').click();
    await settle();
    expect(asked('history')).toHaveLength(1);
    press('Back').click();
    await settle();
    press('Look for new saves').click();
    await settle();
    expect(asked('look')).toHaveLength(1);
  });
});

describe('the options', () => {
  const options = async (said) => {
    await show(said);
    press('Options').click();
    await settle();
  };

  it('change the password of the next saves, and say it shuts nobody out', async () => {
    await options(SAVED);
    press('Another password…').click();
    await settle();
    expect(words(panel())).toContain('Whoever knew the old one can still open this case’s saves.');
    const [first, again] = panel().querySelectorAll('input[type="password"]');
    await type(first, 'another one');
    await type(again, 'another one');
    panel().querySelector('form').dispatchEvent(new Event('submit', { bubbles: true, cancelable: true }));
    await settle();
    expect(asked('password')).toEqual([['password', 'c1', 'another one']]);
  });

  it('look on GitHub as the case opens only where it is ticked, and offer it for GitHub alone', async () => {
    await options(SAVED);
    expect(panel().querySelector('input[type="checkbox"]')).toBeNull();
    unmount(live);
    showSavesOf(null);
    document.body.innerHTML = '';
    await options({ ...SAVED, place: GITHUB });
    const box = panel().querySelector('input[type="checkbox"]');
    expect(box.checked).toBe(false);
    box.checked = true;
    box.dispatchEvent(new Event('change', { bubbles: true }));
    await settle();
    expect(asked('watch')).toEqual([['watch', 'c1', true]]);
  });

  it('share this case alone, whole and under a new password, which it is followed under from then on', async () => {
    await options({ ...SAVED, place: GITHUB });
    press('Share this case…').click();
    await settle();
    expect(words(panel())).toContain('Your other cases stay where they are.');
    await place('desk/quay-7');
    expect(asked('choose')).toEqual([]);
    expect(words(panel())).toContain('22 pictures, with every link.');
    expect(words(panel())).toContain('It opens none of the saves made so far.');
    expect(words(panel())).toContain('The saves made so far stay in kestrel/azimut-cases');
    expect(press('Share 412 MB').disabled).toBe(true);
    for (const field of panel().querySelectorAll('input[type="password"]')) await type(field, 'for the desk');
    await submit();
    expect(asked('share')).toEqual([['share', 'c1', { kind: 'github', repo: 'desk/quay-7', name: 'desk/quay-7', where: 'desk/quay-7' }, 'for the desk']]);
    expect(words(panel().querySelector('h3'))).toBe('Sharing');

    // one that failed is prepared again where it was, the place still chosen
    state = { ...SAVED, place: GITHUB };
    finish({ state: 'failed', error: 'the token may not do that in desk/quay-7' });
    await settle();
    expect($('[role="alert"]').textContent).toBe('It was not shared. The token may not do that in desk/quay-7.');
    expect(words(panel().querySelector('.to'))).toBe('To desk/quay-7');
    press('Paste a token').click();
    await settle();
    expect(words(panel())).toContain('Token for desk');
    await type(panel().querySelector('input'), 'github_pat_desk');
    await submit();
    expect(press('Share 412 MB')).toBeTruthy();

    for (const field of panel().querySelectorAll('input[type="password"]')) await type(field, 'for the desk');
    await submit();
    state = { ...SAVED, place: { kind: 'github', repo: 'desk/quay-7', name: 'desk/quay-7', where: 'desk/quay-7' } };
    finish({ state: 'done', result: { files: 214, expected: 214, sent: 9 } });
    await settle();
    expect(words(panel().querySelector('h3'))).toBe('Shared');
    expect(words(panel())).toContain('All 214 files are in desk/quay-7, checked.');
    expect(words(panel())).toContain('Another place, with desk/quay-7 and the password.');
  });

  it('stop saving after a second press, the saves left where they are', async () => {
    await options(SAVED);
    expect(words(panel())).toContain('The saves stay in OneDrive, and the password still opens them.');
    press('Stop…').click();
    await settle();
    expect(asked('stop')).toEqual([]);
    state = NEW;
    press('Stop now').click();
    await settle();
    expect(asked('stop')).toEqual([['stop', 'c1']]);
    expect(panel()).toBeNull();
    expect(words(button())).toBe('Save online');
  });
});

describe('every state of the panel', () => {
  it('gives every control a title', async () => {
    const states = [NEW, { ...NEW, place: null }, { ...SAVED, place: GITHUB, error: 'GitHub refused the token for kestrel' }, SAVED, { ...SAVED, due: DUE }, { ...SAVED, theirs: HERON }, { ...SAVED, place: GITHUB },
      { ...SAVED, due: DUE, theirs: { ...HERON, apart: true } }, { ...SAVED, error: 'the folder x is not there' }];
    for (const said of states) {
      await show(said);
      for (const one of document.querySelectorAll('button, input, select, a, summary')) expect(one.title, one.outerHTML).not.toBe('');
      unmount(live);
      live = null;
      showSavesOf(null);
      document.body.innerHTML = '';
    }
  });
});
