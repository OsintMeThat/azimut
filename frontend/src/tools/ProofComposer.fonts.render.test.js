// @vitest-environment happy-dom
/**
 * Geo Proof's font menu with the analyst's own fonts, actually mounted: the families of
 * Settings → Fonts listed under their own heading after the shipped faces, and a proof
 * set in one this computer lacks keeping its name, said in one line, never rewritten.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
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

const { api } = vi.hoisted(() => ({
  api: { get: vi.fn(), put: vi.fn(async () => ({})), post: vi.fn(async () => ({})), del: vi.fn(async () => ({})) },
}));
vi.mock('../lib/api.js', () => ({ api }));

const { caseState, uiState } = await import('../lib/state.svelte.js');
const { fontLibrary } = await import('../lib/fontLibrary.svelte.js');
const { MISSING_FONT_LINE } = await import('../lib/proofFonts.js');
const { default: ProofComposer } = await import('./ProofComposer.svelte');

const CASE = { id: 'case-1', folders: [], entities: [] };
const FAMILIES = [{ id: 'own:test-sans', family: 'Test Sans', faces: [
  { key: '1111111111111111', subfamily: 'Regular', weight: [400, 400], style: 'normal', format: 'ttf' }] }];
let font = 'own:test-sans';

function answer(path) {
  if (path === '/api/fonts') return { families: FAMILIES };
  if (path.endsWith('/proofs')) return [{ name: 'convoy', title: 'Convoy at the gate', updated_at: '2026-11-01T10:00:00Z', png: 'proofs/convoy.png' }];
  if (path.endsWith('/proofs/convoy')) return { title: 'Convoy at the gate', panels: [], pastes: [], shapes: [], font };
  if (path.includes('/entities/lookup')) return { entity: { id: 'e1', type: 'proof' } };
  if (path.includes('/entities')) return { items: [], next: null };
  return [];
}

let target;
let app;

const settle = async () => {
  for (let i = 0; i < 8; i += 1) await new Promise((resolve) => setTimeout(resolve, 0));
  flushSync();
};
const menu = () => target.querySelector('select[aria-label="proof font"]');
const line = () => [...target.querySelectorAll('.side-hint')].find((node) => node.textContent.includes('Settings → Fonts'));

async function open(fontOfProof) {
  font = fontOfProof;
  app = mount(ProofComposer, { target });
  flushSync();
  await settle();
  uiState.openProof = 'convoy';
  flushSync();
  await settle();
}

beforeEach(async () => {
  api.get.mockReset();
  api.get.mockImplementation(async (path) => answer(path));
  history.replaceState(null, '', '#proof');
  caseState.current = CASE;
  uiState.tool = 'proof';
  await fontLibrary.load(true);
  target = document.createElement('div');
  document.body.append(target);
});

afterEach(() => {
  if (app) unmount(app);
  app = null;
  caseState.current = null;
  document.body.innerHTML = '';
});

describe('the analyst\'s own fonts in Geo Proof', () => {
  it('lists them under Your fonts after the shipped faces, and sets the proof in one', async () => {
    await open('own:test-sans');

    const group = menu().querySelector('optgroup');
    expect(group.getAttribute('label')).toBe('Your fonts');
    expect([...group.querySelectorAll('option')].map((option) => [option.value, option.textContent])).toEqual([['own:test-sans', 'Test Sans']]);
    expect([...menu().options].findIndex((option) => option.value === 'own:test-sans'))
      .toBeGreaterThan([...menu().options].findIndex((option) => option.value === 'system'));
    expect(menu().value).toBe('own:test-sans');
    expect(line()).toBeUndefined();
  });

  it('keeps a font this computer lacks, says so in one line, and lets another be picked', async () => {
    await open('own:gone-sans');

    expect(menu().value).toBe('own:gone-sans');
    const kept = [...menu().options].find((option) => option.value === 'own:gone-sans');
    expect(kept.disabled).toBe(true);
    expect(kept.textContent).toBe('gone-sans');
    expect(line().textContent.trim()).toBe(MISSING_FONT_LINE);

    menu().value = 'own:test-sans';
    menu().dispatchEvent(new Event('change', { bubbles: true }));
    flushSync();
    expect(line()).toBeUndefined();
    expect([...menu().options].some((option) => option.value === 'own:gone-sans')).toBe(false);
  });
});
