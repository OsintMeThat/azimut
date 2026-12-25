// @vitest-environment happy-dom
/**
 * The view that puts two people's work together, mounted: every question is the thing itself, the
 * press stays off until each has an answer, and leaving changes nothing.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { flushSync, mount, unmount } from 'svelte';

const get = vi.fn();
const post = vi.fn();
vi.mock('../../lib/api.js', () => ({ api: { get: (...args) => get(...args), post: (...args) => post(...args), put: vi.fn(), del: vi.fn() } }));
// the map is an engine of its own, and its own test is Home's: here it is the two spots
vi.mock('../../lib/map/engine.js', () => ({ createMapEngine: async () => { throw new Error('no WebGL'); } }));
const { default: JoinWork } = await import('./JoinWork.svelte');
const { saves } = await import('../../lib/saves.svelte.js');
const { uiState } = await import('../../lib/state.svelte.js');
const { forgetAnswers } = await import('../../lib/joinWords.js');

const PLACE = { id: 'a', type: 'place', name: 'The launch', options: ['mine', 'theirs'],
  show: { kind: 'position', mine: { lat: 29.6716, lon: -84.8653 }, theirs: { lat: 29.6718, lon: -84.8649 }, metres: 40 } };
const NOTE = { id: 'b', type: 'note', name: 'Shoreline', options: ['mine', 'theirs', 'both'],
  show: { kind: 'text', before: 'The launch is ashore,', mine: 'its hull whole.', theirs: 'holed at the stern.', after: '' } };
const PICTURE = { id: 'c', type: 'proof', name: 'Plate 3', options: ['mine', 'theirs', 'both'], show: { kind: 'picture' } };
const VALUES = { id: 'd', type: 'vessel', name: 'Boat 14', options: ['mine', 'theirs'],
  show: { kind: 'values', rows: [{ field: 'Class', mine: 'Yacht', theirs: 'Launch' }, { field: 'Flag', mine: '', theirs: 'Malta' }] } };
const GONE = { id: 'e', type: 'place', name: 'Old pier', options: ['mine', 'theirs'], show: { kind: 'removed', by: 'theirs' } };

const plan = (choices, more = {}) => ({ plan: 'p1', by: 'Heron', since: null, coming: { count: 2, entries: [{ type: 'media', added: 2, changed: 0, removed: 0 }], pictures: ['data:image/png;base64,'] },
  renamed: [], choices, ...more });
const run = (more) => ({ id: 'r', kind: 'join', state: 'done', stage: 'opening', done: 0, total: 0, error: '', result: {}, ...more });

let app;
async function open(choices, { props = {}, prepared = run({ result: plan(choices) }), applied = run({ result: { applied: true } }) } = {}) {
  get.mockResolvedValue([]);
  post.mockImplementation(async (path) => (path.endsWith('/join/apply') ? applied : path.endsWith('/join') ? prepared : {}));
  app = mount(JoinWork, { target: document.body, props: { caseId: 'case', ...props } });
  await vi.waitFor(() => {
    flushSync();
    expect(document.querySelector('.question, [role="alert"], .quiet')).toBeTruthy();
  });
}
const button = (label) => [...document.querySelectorAll('button')].find((one) => one.textContent.trim() === label);
const together = () => [...document.querySelectorAll('footer button')].at(-1);
const line = (words) => [...document.querySelectorAll('.line')].find((one) => one.textContent.includes(words));
const press = (key) => {
  window.dispatchEvent(new KeyboardEvent('keydown', { key, bubbles: true, cancelable: true }));
  flushSync();
};
const click = (node) => {
  node.click();
  flushSync();
};

beforeEach(() => {
  forgetAnswers('case');
  saves.state = { me: 'Kestrel', theirs: { by: 'Heron', mine: false } };
  uiState.tool = 'overview';
});
afterEach(() => {
  unmount(app);
  document.body.innerHTML = '';
  vi.clearAllMocks();
  vi.useRealTimers();
});

describe('two questions', () => {
  it('stand side by side, each naming who, and the press waits for both', async () => {
    const [onclose, onjoined] = [vi.fn(), vi.fn()];
    await open([PLACE, NOTE], { props: { onclose, onjoined } });
    expect(document.querySelector('h2').textContent).toBe('Heron worked on this case too');
    expect([...document.querySelectorAll('.question h3')].map((one) => one.textContent)).toEqual(['Where is “The launch”?', 'What does “Shoreline” say?']);
    expect(together().disabled).toBe(true);
    click(line('29.67180'));
    expect(together().disabled).toBe(true);
    click(line('its hull whole.'));
    expect(line('its hull whole.').getAttribute('aria-pressed')).toBe('true');
    expect(together().disabled).toBe(false);
    click(together());
    await vi.waitFor(() => expect(onclose).toHaveBeenCalled());
    expect(post).toHaveBeenCalledWith('/api/cases/case/online/join/apply', { plan: 'p1', choices: { a: 'theirs', b: 'mine' } });
    expect(onjoined).toHaveBeenCalledWith({ applied: true });
    expect(onjoined.mock.invocationCallOrder[0]).toBeLessThan(onclose.mock.invocationCallOrder[0]);
  });

  it('take both wordings where the note can hold them', async () => {
    await open([PLACE, NOTE]);
    expect([...document.querySelectorAll('button')].filter((one) => one.textContent.trim() === 'Keep both')).toHaveLength(1);
    click(button('Keep both'));
    expect(button('Keep both').getAttribute('aria-pressed')).toBe('true');
  });

  it('are answered from the keyboard, the first one still open', async () => {
    await open([PLACE, NOTE]);
    press('1');
    press('3');
    click(together());
    await vi.waitFor(() => expect(post).toHaveBeenCalledWith(expect.stringMatching(/apply$/), { plan: 'p1', choices: { a: 'mine', b: 'both' } }));
  });
});

describe('many questions', () => {
  const MANY = [NOTE, PICTURE, VALUES, GONE];

  it('are asked one at a time, the next one coming by itself', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    await open(MANY);
    expect(document.querySelectorAll('.question')).toHaveLength(1);
    expect(document.querySelector('.at').textContent).toBe('1 of 4');
    press('2');
    expect(document.querySelector('.at').textContent).toBe('1 of 4');
    vi.advanceTimersByTime(400);
    flushSync();
    expect(document.querySelector('.at').textContent).toBe('2 of 4');
    expect([...document.querySelectorAll('.picture img')].map((one) => one.getAttribute('src'))).toEqual([
      '/api/cases/case/online/join/p1/picture/c/mine', '/api/cases/case/online/join/p1/picture/c/theirs']);
    expect(document.querySelector('nav li').textContent).toContain('Heron');
    press('ArrowDown');
    expect(document.querySelector('table').textContent).toContain('nothing');
    click([...document.querySelectorAll('.value')].find((one) => one.textContent === 'Malta'));
    expect(document.querySelector('thead .on').textContent.trim()).toBe('Heron');
    press('ArrowUp');
    expect(document.querySelector('.at').textContent).toBe('2 of 4');
  });

  it('left are answered one way in one press, those already answered kept', async () => {
    await open(MANY);
    expect(button('All mine')).toBeTruthy();
    press('3');
    click(button('Heron’s for the rest'));
    expect(button('Mine for the rest')).toBeUndefined();
    click(together());
    await vi.waitFor(() => expect(post).toHaveBeenCalledWith(expect.stringMatching(/apply$/), { plan: 'p1', choices: { b: 'both', c: 'theirs', d: 'theirs', e: 'theirs' } }));
  });

  it('shows the pictures one over the other, Escape going back to the question alone', async () => {
    const onclose = vi.fn();
    await open([PICTURE, VALUES, GONE], { props: { onclose } });
    click(button('Look closer'));
    const shown = () => document.querySelector('.over img.shown').getAttribute('src');
    expect(shown()).toMatch(/mine$/);
    press('ArrowRight');
    expect(shown()).toMatch(/theirs$/);
    press('Escape');
    expect(document.querySelector('.over')).toBeNull();
    expect(onclose).not.toHaveBeenCalled();
  });
});

describe('leaving', () => {
  it('changes nothing and keeps the answers for the next time', async () => {
    const onclose = vi.fn();
    await open([PLACE, NOTE], { props: { onclose } });
    press('1');
    press('Escape');
    expect(onclose).toHaveBeenCalled();
    expect(post.mock.calls.every(([path]) => path.endsWith('/join'))).toBe(true);
    unmount(app);
    await open([PLACE, NOTE]);
    expect(line('29.67160').getAttribute('aria-pressed')).toBe('true');
  });

  it('by another tool of the rail is Later', async () => {
    const onclose = vi.fn();
    await open([PLACE, NOTE], { props: { onclose } });
    uiState.tool = 'satellite';
    flushSync();
    expect(onclose).toHaveBeenCalled();
  });

  it('while both saves are read stops that reading', async () => {
    get.mockImplementation(async (path) => (path.includes('/runs/') ? run({ state: 'running', stage: 'fetching', done: 1, total: 4 }) : []));
    post.mockResolvedValue(run({ state: 'running', stage: 'fetching', done: 1, total: 4 }));
    app = mount(JoinWork, { target: document.body, props: { caseId: 'case' } });
    await vi.waitFor(() => {
      flushSync();
      expect(document.querySelector('[role="progressbar"]').getAttribute('aria-valuenow')).toBe('25');
    });
    expect(together().disabled).toBe(true);
    unmount(app);
    expect(post).toHaveBeenCalledWith('/api/saves/runs/r/cancel', {});
    app = mount(JoinWork, { target: document.body, props: { caseId: 'case' } });
  });
});

describe('what can go wrong', () => {
  it('is said, with a way to try again', async () => {
    await open([], { prepared: run({ state: 'failed', error: 'the folder is not there' }) });
    expect(document.querySelector('[role="alert"]').textContent).toBe('The folder is not there.');
    post.mockResolvedValue(run({ result: plan([NOTE]) }));
    click(button('Try again'));
    await vi.waitFor(() => {
      flushSync();
      expect(line('its hull whole.')).toBeTruthy();
    });
  });

  it('while applying keeps the answers and the view', async () => {
    const onclose = vi.fn();
    await open([NOTE], { props: { onclose }, applied: run({ state: 'failed', error: 'Heron saved again meanwhile' }) });
    press('1');
    click(together());
    await vi.waitFor(() => {
      flushSync();
      expect(document.querySelector('[role="alert"]')?.textContent).toBe('Heron saved again meanwhile.');
    });
    expect(together().disabled).toBe(false);
    expect(onclose).not.toHaveBeenCalled();
  });

  it('because the case moved on has it read again, the answers kept', async () => {
    await open([NOTE], { applied: run({ state: 'failed', error: 'the case changed since; look at what comes in again' }) });
    press('1');
    click(together());
    await vi.waitFor(() => {
      flushSync();
      expect(button('Look again')).toBeTruthy();
    });
    click(button('Look again'));
    await vi.waitFor(() => {
      flushSync();
      expect(line('its hull whole.')?.getAttribute('aria-pressed')).toBe('true');
    });
    expect(post.mock.calls.filter(([path]) => path.endsWith('/join'))).toHaveLength(2);
    expect(document.querySelector('[role="alert"]')).toBeNull();
  });

  it('leaves nothing to ask when nothing was changed twice', async () => {
    await open([]);
    expect(document.querySelector('header').textContent).toContain('Nothing needs you.');
    expect(together().disabled).toBe(false);
  });

  it('says what else an answer decides where the question shows only the first', async () => {
    await open([{ ...NOTE, more: 2 }, PLACE]);
    expect([...document.querySelectorAll('.more')].map((one) => one.textContent)).toEqual(['This answer also goes for two other passages not shown here.']);
  });
});
