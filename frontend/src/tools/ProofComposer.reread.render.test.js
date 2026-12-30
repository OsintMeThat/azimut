// @vitest-environment happy-dom
/**
 * A saved proof open in Geo Proof while a program writes to it: Scout changes its words, or
 * renames it. The page follows, and changes not saved are never taken off it unasked.
 */
import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import { flushSync, mount, unmount } from 'svelte';

// The canvas is not the subject here, and happy-dom draws nothing: Konva answers anything
// asked of it with a stand-in that answers in turn.
vi.mock('konva', () => {
  const fake = () => {
    const own = new Map();
    return new Proxy(function () {}, {
      get(_, key) {
        if (key === Symbol.toPrimitive) return () => 0;
        if (key === Symbol.iterator) return function* () {};
        if (key === 'then' || key === 'toJSON') return undefined;
        if (!own.has(key)) own.set(key, fake());
        return own.get(key);
      },
      set(_, key, value) {
        own.set(key, value);
        return true;
      },
      apply: () => fake(),
      construct: () => fake(),
    });
  };
  return { default: fake() };
});

// happy-dom loads no picture: each panel's image is there at once
const loaded = vi.hoisted(() => []);
vi.mock('../lib/composer.js', async (original) => ({
  ...(await original()),
  loadImage: async (url) => {
    loaded.push(decodeURIComponent(url));
    return { width: 400, height: 300, naturalWidth: 400, naturalHeight: 300 };
  },
}));

// nor encodes one
vi.mock('../lib/pngPicture.js', () => ({ pngBase64: async () => 'cGljdHVyZQ==', pngBlob: async () => new Blob([]) }));

const { api } = vi.hoisted(() => ({
  api: { get: vi.fn(), put: vi.fn(async () => ({})), post: vi.fn(async () => ({})), del: vi.fn(async () => ({})) },
}));
vi.mock('../lib/api.js', () => ({ api }));

const { caseState, uiState } = await import('../lib/state.svelte.js');
const { dispatch } = await import('../lib/events.js');
const { default: ProofComposer } = await import('./ProofComposer.svelte');

const PHOTO = 'media/ridge.png';
const specOf = (name) => `proofs/.meta/${name}.json`;
let server; // the proof as the case holds it: `{ name, spec }`, null once deleted

function answer(path) {
  const asked = path.match(/\/proofs\/([^/?]+)$/);
  if (asked) {
    if (decodeURIComponent(asked[1]) !== server?.name) throw Object.assign(new Error('proof not found'), { status: 404 });
    return structuredClone({ ...server.spec, title: server.name });
  }
  const entity = server && { id: 'e_1', type: 'proof', label: server.name, attrs: { spec: specOf(server.name) } };
  if (path.includes('/entities/lookup')) {
    const value = new URLSearchParams(path.split('?')[1]).get('value');
    return { entity: entity?.attrs.spec === value ? entity : null };
  }
  if (path.includes('/entities')) return { items: entity ? [entity] : [], next_cursor: null };
  if (path.includes('/geolocating')) return { geolocating: null, joins: [] };
  if (path.includes('/scenes')) return { video: null, scenes: [], files: [] };
  return [];
}

let target;
let app;
const settle = async (wait = 0) => {
  if (wait) await new Promise((resolve) => setTimeout(resolve, wait));
  for (let i = 0; i < 12; i += 1) await new Promise((resolve) => setTimeout(resolve, 0));
  flushSync();
};
const changed = async () => {
  dispatch({ type: 'changed', case_id: 'case-1' });
  await settle(340);
};
const caseMoved = async () => {
  caseState.rev += 1;
  flushSync();
  await settle();
};
const fields = () => [...target.querySelectorAll('input, textarea')].map((field) => field.value);
const told = () => uiState.toasts.map((toast) => toast.message);

beforeEach(async () => {
  uiState.toasts.length = 0;
  server = { name: 'Ridge', spec: {
    azimut_proof: 1, ink: 'page', description: 'The first words', shapes: [], notes: {}, updated_at: '2026-12-22T10:00:00Z',
    panels: [{ id: 'p1', src: PHOTO, row: 0, x: 0, y: 0, width: 400, height: 300, scale: 1, caption: 'A ridge', meta: { kind: 'media' } }],
  } };
  api.get.mockReset();
  api.get.mockImplementation(async (path) => answer(path));
  api.post.mockClear();
  api.put.mockClear();
  history.replaceState(null, '', '#proof');
  caseState.current = { id: 'case-1', folders: [], entities: [] };
  uiState.tool = 'proof';
  target = document.createElement('div');
  document.body.append(target);
  app = mount(ProofComposer, { target });
  flushSync();
  await settle();
  uiState.openProof = 'Ridge';
  flushSync();
  await settle();
});

afterEach(() => {
  if (app) unmount(app);
  app = null;
  caseState.current = null;
  document.body.innerHTML = '';
});

it('opens on the words the case holds', () => {
  expect(fields()).toContain('The first words');
});

it('shows what a program wrote without opening the proof again', async () => {
  server.spec.description = 'What Scout wrote';
  server.spec.updated_at = '2026-12-22T10:05:00Z';
  await changed();
  expect(fields()).toContain('What Scout wrote');
  expect(told()).toEqual([]);
});

it('leaves the page alone when a program wrote elsewhere in the case', async () => {
  const before = target.innerHTML;
  server.spec.updated_at = '2026-12-22T10:05:00Z';
  await changed();
  expect(target.innerHTML).toBe(before);
});

it('keeps changes not saved, says so once, and shows the other version when asked', async () => {
  const field = [...target.querySelectorAll('textarea, input')].find((one) => one.value === 'The first words');
  field.value = 'My own words';
  field.dispatchEvent(new Event('input', { bubbles: true }));
  await settle();
  server.spec.description = 'What Scout wrote';
  await changed();
  await changed();
  expect(fields()).toContain('My own words');
  expect(told().filter((message) => message.includes('changed outside Geo Proof'))).toHaveLength(1);

  uiState.toasts.find((toast) => toast.message.includes('changed outside Geo Proof')).action.onClick();
  await settle();
  expect(fields()).toContain('What Scout wrote');
});

it('follows a rename instead of calling the proof deleted', async () => {
  server.name = 'Ridge near Dahidah';
  await caseMoved();
  await settle(340);
  expect(told()).toEqual([]);
  expect(fields()).toContain('Ridge near Dahidah');
});

it('still says a deleted proof is gone', async () => {
  server = null;
  await caseMoved();
  expect(told()).toEqual(['The saved proof was deleted. Saving now creates a new one']);
});

const redrawn = () => api.put.mock.calls.filter(([path]) => path.endsWith('/proofs/Ridge/picture'));

it('draws the saved picture again when a program changed the page', async () => {
  api.put.mockClear();
  Object.assign(server.spec, { description: 'What Scout wrote', updated_at: '2026-12-22T10:05:00Z', picture_behind: 'c1' });
  await changed();
  await settle();
  expect(redrawn()).toHaveLength(1);
  expect(redrawn()[0][1].behind).toBe('c1');
  // the picture's own write is no change to show
  delete server.spec.picture_behind;
  await changed();
  expect(redrawn()).toHaveLength(1);
});

it('draws it on opening a proof changed while it was closed, and only then', async () => {
  api.put.mockClear();
  unmount(app);
  server.spec.picture_behind = 'c1';
  app = mount(ProofComposer, { target });
  await settle();
  uiState.openProof = 'Ridge';
  await settle();
  expect(redrawn()).toHaveLength(1);
});

it('leaves the picture alone when it is the page', () => {
  expect(redrawn()).toHaveLength(0);
});
