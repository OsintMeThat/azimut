// @vitest-environment happy-dom
/**
 * A save, To Post and a move to another slide, and what each asks of the case. A proof with
 * nothing to save goes to Post as it is; a picture is encoded while the analyst goes on; the
 * next slide opens before the case is read again.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { flushSync, mount, unmount } from 'svelte';

// The canvas is not the subject here, and happy-dom draws nothing: Konva answers anything
// asked of it with a stand-in that answers in turn.
const { handles } = vi.hoisted(() => ({ handles: new Map() }));
vi.mock('konva', () => {
  const fake = () => {
    const own = new Map();
    return new Proxy(function () {}, {
      get(_, key) {
        if (key === Symbol.toPrimitive) return () => 0;
        if (key === Symbol.iterator) return function* () {};
        if (key === 'then' || key === 'toJSON') return undefined;
        if (key === 'isDragging' || key === 'isTransforming') return () => false; // nothing in hand, so the page is drawn
        if (!own.has(key)) own.set(key, fake());
        return own.get(key);
      },
      set(_, key, value) {
        own.set(key, value);
        return true;
      },
      apply: () => fake(),
      construct: (_, [config]) => {
        const node = fake();
        // the crop handles, moved by a test as a hand would
        if (config?.cropKey) node.on = (name, fn) => handles.set(`${config.cropKey} ${name}`, fn);
        return node;
      },
    });
  };
  return { default: fake() };
});
vi.mock('../lib/composer.js', async (original) => ({
  ...(await original()),
  loadImage: async () => ({ width: 400, height: 300, naturalWidth: 400, naturalHeight: 300 }),
}));

// the encoding answers when the test says so
const { encode } = vi.hoisted(() => ({ encode: { run: null } }));
vi.mock('../lib/pngPicture.js', () => ({ pngBase64: vi.fn(() => encode.run()), pngBlob: vi.fn() }));

const { api } = vi.hoisted(() => ({ api: { get: vi.fn(), put: vi.fn(), post: vi.fn(), patch: vi.fn(), del: vi.fn() } }));
vi.mock('../lib/api.js', () => ({ api }));

const { caseState, prefs, uiState } = await import('../lib/state.svelte.js');
const { pngBase64 } = await import('../lib/pngPicture.js');
const { default: ProofComposer } = await import('./ProofComposer.svelte');
const { drawnWith } = await import('./proof/drawnWith.js');

const VIDEO = 'media/clip.mp4';
const specOf = (name) => `proofs/.meta/${name}.json`;
let server; // the proofs as the case holds them, by name
let asked; // every request, in order

const drawnNow = drawnWith({ program: 'ProofComposer.svelte' }); // by the build under test, printing nothing of Settings
const proof = (extra = {}) => ({
  azimut_proof: 1, ink: 'page', description: 'The first words', shapes: [], notes: {}, thumb: 'proofs/.thumbs/x.webp', drawn_with: drawnNow,
  scene: { video: VIDEO, moments: [{ start: 1, end: 2 }] }, updated_at: '2026-12-22T10:00:00Z',
  panels: [{ id: 'p1', src: 'media/frame.png', row: 0, x: 0, y: 0, natural: [400, 300], scale: 1, caption: '', meta: { kind: 'media' } }],
  ...extra,
});
const entity = (name) => ({ id: `e_${name}`, type: 'proof', label: name, attrs: { spec: specOf(name), path: `proofs/${name}.png` } });

function answer(path) {
  if (path === '/api/cases/case-1') return { id: 'case-1', name: 'One', folders: [] };
  const named = path.match(/\/proofs\/([^/?]+)$/);
  if (named) {
    const held = server[decodeURIComponent(named[1])];
    if (!held) throw Object.assign(new Error('proof not found'), { status: 404 });
    return structuredClone({ ...held, title: decodeURIComponent(named[1]), whenZoneStated: held.when ? 'Asia/Aden' : null });
  }
  if (path.includes('/entities/lookup')) {
    const value = new URLSearchParams(path.split('?')[1]).get('value');
    const name = Object.keys(server).find((one) => specOf(one) === value);
    return { entity: name ? entity(name) : null };
  }
  if (path.includes('/entities')) return { items: Object.keys(server).map(entity), next_cursor: null };
  if (path.includes('/geolocating')) return { geolocating: null, joins: [] };
  if (path.includes('/scenes?video=')) {
    return { video: VIDEO, used: {}, taken: [], collages: [], geolocating: null, scenes: Object.keys(server).map((name, i) => ({
      kind: 'proof', proof: name, title: name, id: `e_${name}`, video: VIDEO, state: 'proved', moments: [{ start: i, end: i + 1 }], start: i, end: i + 1, thumb: null,
    })) };
  }
  if (path.includes('/scenes')) return { files: [], geolocating: null };
  return [];
}

let target;
let app;
const settle = async (wait = 0) => {
  if (wait) await new Promise((resolve) => setTimeout(resolve, wait));
  for (let i = 0; i < 12; i += 1) await new Promise((resolve) => setTimeout(resolve, 0));
  flushSync();
};
const button = (text) => [...target.querySelectorAll('button')].find((one) => one.textContent.trim() === text);
const press = async (text) => {
  button(text).click();
  await settle();
};
const words = () => target.querySelector('textarea.desc-input');
const type = async (text) => {
  words().value = text;
  words().dispatchEvent(new Event('input', { bubbles: true }));
  await settle();
};
const saves = () => api.post.mock.calls.filter(([path]) => path.endsWith('/proofs'));
const times = (what) => asked.filter((one) => one === what).length;
/** Pull the right mark of the picture's crop to its left edge, and leave the marks on. */
const crop = async () => {
  handles.clear();
  [...target.querySelectorAll('button')].find((one) => /^Crop /.test(one.getAttribute('aria-label') ?? '')).click();
  await settle();
  for (const step of ['dragstart', 'dragmove', 'dragend']) handles.get(`e ${step}`)({});
  await settle();
};
const altRight = () => window.dispatchEvent(new KeyboardEvent('keydown', { key: 'ArrowRight', altKey: true, bubbles: true }));

async function start(proofs) {
  server = proofs;
  app = mount(ProofComposer, { target });
  flushSync();
  await settle();
  uiState.openProof = Object.keys(proofs)[0];
  flushSync();
  await settle();
  asked = [];
  pngBase64.mockClear();
}

beforeEach(() => {
  asked = [];
  uiState.toasts.length = 0;
  uiState.postProof = null;
  uiState.tool = 'proof';
  prefs.signatureHandle = '@desk';
  encode.run = async () => 'cGljdHVyZQ==';
  for (const [verb, act] of Object.entries({
    get: async (path) => answer(path),
    put: async () => ({}),
    post: async (path, body) => {
      if (!path.endsWith('/proofs')) return path.includes('/ties') ? { ties: [] } : {};
      const from = server[body.rename_from] ?? {};
      if (body.rename_from !== body.title) delete server[body.rename_from];
      server[body.title] = { ...structuredClone(body.spec), scene: from.scene, thumb: 'proofs/.thumbs/x.webp', drawn_with: body.drawn_with };
      return { id: `e_${body.title}`, name: body.title, title: body.title, png: `proofs/${body.title}.png`, thumb: 'proofs/.thumbs/x.webp', when_zone: null };
    },
  })) {
    api[verb].mockReset();
    api[verb].mockImplementation(async (path, body) => {
      asked.push(`${verb} ${path.replace('/api/cases/case-1', '')}`);
      return act(path, body);
    });
  }
  history.replaceState(null, '', '#proof');
  caseState.current = { id: 'case-1', folders: [] };
  target = document.createElement('div');
  document.body.append(target);
});
afterEach(() => {
  if (app) unmount(app);
  app = null;
  caseState.current = null;
  document.body.innerHTML = '';
});

describe('To Post', () => {
  it('sends a proof with nothing to save as it is: no picture drawn, nothing written', async () => {
    await start({ Ridge: proof({ when: '2026-12-01' }) });
    await press('To Post');
    expect(uiState.tool).toBe('post');
    expect(uiState.postProof).toMatchObject({
      title: 'Ridge', png: 'proofs/Ridge.png', description: 'The first words', when: '2026-12-01', whenZone: 'Asia/Aden',
      moments: [{ start: 1, end: 2 }],
    });
    expect(saves()).toHaveLength(0);
    expect(pngBase64).not.toHaveBeenCalled();
    expect(asked).toEqual(['get /proofs/Ridge']);
  });

  it('saves first what changed, and sends that', async () => {
    await start({ Ridge: proof() });
    await type('Other words');
    await press('To Post');
    expect(saves()).toHaveLength(1);
    expect(uiState.postProof).toMatchObject({ description: 'Other words', png: 'proofs/Ridge.png' });
    // and what was just saved goes as it is the next time
    uiState.tool = 'proof';
    uiState.postProof = null;
    await settle();
    await press('To Post');
    expect(saves()).toHaveLength(1);
    expect(uiState.postProof).toMatchObject({ description: 'Other words' });
  });

  it('draws the picture again when it prints a handle that is not the one of Settings', async () => {
    await start({ Ridge: proof({ signatureText: { anchor: 'bl', size: 20 } }) });
    await press('To Post'); // drawn without the handle: drawn once more
    expect(saves()).toHaveLength(1);
    const again = async () => {
      uiState.tool = 'proof';
      await settle();
      await press('To Post');
    };
    await again();
    expect(saves()).toHaveLength(1);
    prefs.signatureHandle = '@other';
    await again();
    expect(saves()).toHaveLength(2);
  });

  it.each([
    ['whose picture is behind', { picture_behind: 'c1' }],
    ['a program changed meanwhile', { description: 'What a program wrote' }],
    ['with no picture yet', { thumb: null }],
    ['drawn by an older build', { drawn_with: drawnWith({ program: 'ProofComposer-old.js' }) }],
    ['saved before the build was kept', { drawn_with: undefined }],
  ])('saves a proof %s, as it always did', async (_what, changed) => {
    await start({ Ridge: proof() });
    Object.assign(server.Ridge, changed);
    await press('To Post');
    expect(saves()).toHaveLength(1);
    expect(uiState.tool).toBe('post');
  });

  it('keeps a crop still under its marks, and never sends the picture that shows what it hides', async () => {
    await start({ Ridge: proof() });
    await crop();
    await press('To Post');
    expect(saves()).toHaveLength(1);
    expect(saves()[0][1].spec.panels[0].crop).toBeTruthy();
    expect(uiState.tool).toBe('post');
  });

  it('is dropped once another proof took the page while the case answered', async () => {
    await start({ Ridge: proof(), Square: proof({ description: 'The square' }) });
    let goOn;
    api.get.mockImplementationOnce(async (path) => {
      await new Promise((resolve) => (goOn = resolve));
      return answer(path);
    });
    await press('To Post');
    altRight();
    await settle();
    expect(words().value).toBe('The square');
    goOn();
    await settle();
    expect(saves()).toHaveLength(0);
    expect(uiState.postProof).toBeNull();
    expect(uiState.tool).toBe('proof');
  });
});

describe('a save', () => {
  /** Press Save and hold the encoding; the answer lets it go on. */
  const saving = async () => {
    let done;
    encode.run = () => new Promise((resolve) => (done = () => resolve('cGljdHVyZQ==')));
    await press('Save proof');
    return async () => {
      done();
      await settle();
    };
  };

  it('keeps what is typed while its picture is encoded, still to save', async () => {
    await start({ Ridge: proof() });
    await type('Saved words');
    const goOn = await saving();
    await type('Typed meanwhile');
    await goOn();
    expect(saves()[0][1].spec.description).toBe('Saved words');
    expect(words().value).toBe('Typed meanwhile');
    encode.run = async () => 'cGljdHVyZQ==';
    await press('To Post');
    expect(saves()).toHaveLength(2);
    expect(saves()[1][1].spec.description).toBe('Typed meanwhile');
  });

  it('holds the crop still under its marks, as its picture does', async () => {
    await start({ Ridge: proof() });
    await crop();
    await press('Save proof');
    expect(saves()[0][1].spec.panels[0].crop).toBeTruthy();
    await press('To Post'); // and leaves nothing to save
    expect(saves()).toHaveLength(1);
    expect(uiState.tool).toBe('post');
  });

  it('never gives its name to the proof opened meanwhile', async () => {
    await start({ Ridge: proof(), Square: proof({ description: 'The square' }) });
    await type('Saved words');
    const goOn = await saving();
    uiState.openProof = 'Square';
    flushSync();
    await settle();
    [...document.querySelectorAll('button')].find((one) => one.textContent.trim() === 'Leave without saving').click();
    await settle();
    expect(words().value).toBe('The square');
    await goOn();
    expect(server.Ridge.description).toBe('Saved words');
    expect(words().value).toBe('The square');
    encode.run = async () => 'cGljdHVyZQ==';
    await type('The square again');
    await press('Save proof');
    expect(saves()[1][1]).toMatchObject({ rename_from: 'Square', title: 'Square' });
  });

  it('reads the scenes of its video once', async () => {
    await start({ Ridge: proof() });
    await type('Other words');
    asked = [];
    await press('Save proof');
    await settle(500);
    expect(times(`get /scenes?video=${encodeURIComponent(VIDEO)}`)).toBe(1);
  });
});

describe('another slide', () => {
  it('opens before the case is read again, which waits for it', async () => {
    await start({ Ridge: proof(), Square: proof({ description: 'The square' }) });
    await type('Other words');
    asked = [];
    altRight();
    await settle();
    expect(words().value).toBe('The square');
    const [save, next, reload] = ['post /proofs', 'get /proofs/Square', 'get '].map((one) => asked.indexOf(one));
    expect(save).toBeGreaterThan(-1);
    expect(next).toBeGreaterThan(save);
    expect(reload).toBeGreaterThan(next);
    expect(times('get ')).toBe(1);
  });

  it('waits for all that is typed on the way, and for a crop still under its marks', async () => {
    await start({ Ridge: proof(), Square: proof({ description: 'The square' }) });
    await crop();
    const encodings = [];
    encode.run = () => new Promise((resolve) => encodings.push(() => resolve('cGljdHVyZQ==')));
    altRight();
    await settle();
    for (const text of ['one', 'one two']) {
      await type(text);
      encodings.at(-1)();
      await settle();
    }
    expect(words().value).toBe('one two');
    encodings.at(-1)();
    await settle();
    expect(words().value).toBe('The square');
    expect(server.Ridge.description).toBe('one two');
    expect(server.Ridge.panels[0].crop).toBeTruthy();
  });
});
