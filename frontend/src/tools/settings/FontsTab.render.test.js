// @vitest-environment happy-dom
/**
 * Settings › Fonts: the library by family, each with a sample line drawn in it and its
 * face count, an import dropped on the tab and its report, and a family removed after
 * the question.
 */
import { afterEach, expect, it, vi } from 'vitest';
import { flushSync, mount, tick, unmount } from 'svelte';

const mocks = vi.hoisted(() => {
  const families = [
    { id: 'own:test-sans', family: 'Test Sans', faces: [
      { key: '1111111111111111', subfamily: 'Regular', weight: [400, 400], style: 'normal', format: 'ttf' },
      { key: '2222222222222222', subfamily: 'Bold', weight: [700, 700], style: 'normal', format: 'otf' },
    ] },
    { id: 'own:other-serif', family: 'Other Serif', faces: [
      { key: '3333333333333333', subfamily: 'Regular', weight: [400, 400], style: 'normal', format: 'ttf' },
    ] },
  ];
  return {
    families,
    api: {
      get: vi.fn(async () => ({ families })),
      post: vi.fn(async (path, body) => (path === '/api/fonts/remove'
        ? { removed: 1, families: families.filter((family) => !body.families.includes(family.id)) }
        : { added: [{ key: '4444444444444444' }], already: 1,
          skipped: [{ name: 'Pair.ttc', reason: 'a font collection (.ttc) is not taken, import its fonts one by one' }] })),
    },
  };
});
vi.mock('../../lib/api.js', () => ({ api: mocks.api }));

const { default: FontsTab } = await import('./FontsTab.svelte');
const { fontLibrary } = await import('../../lib/fontLibrary.svelte.js');

let held;
afterEach(() => { if (held) unmount(held); held = null; document.body.innerHTML = ''; vi.clearAllMocks(); });
async function show() {
  // the library is one for the app: each test starts from what the server holds
  await fontLibrary.load(true);
  held = mount(FontsTab, { target: document.body });
  for (let round = 0; round < 4; round++) { await tick(); await Promise.resolve(); }
  flushSync();
}
const byLabel = (label) => document.querySelector(`[aria-label="${label}"]`);

it('lists each family once, with its faces and a sample line drawn in it', async () => {
  await show();
  const rows = [...document.querySelectorAll('.family')];
  expect(rows.map((row) => row.querySelector('b').textContent)).toEqual(['Test Sans', 'Other Serif']);
  expect(rows.map((row) => row.querySelector('.count').textContent.trim())).toEqual(['2 faces', '1 face']);
  expect(rows[0].querySelector('.count').getAttribute('title')).toContain('Regular, Bold');
  expect(rows[0].querySelector('.sample').getAttribute('style')).toContain('azimut-own-test-sans');
});

it('says once that a font\'s licence must allow publishing with it', async () => {
  await show();
  expect(document.body.textContent.match(/licence/g)).toHaveLength(1);
  expect(document.body.textContent).toContain('Use a font only if its licence lets you publish pictures set in it.');
});

it('imports what is dropped on it and says what came of each file', async () => {
  await show();
  const drop = new Event('drop', { bubbles: true, cancelable: true });
  const files = [new File(['x'], 'TestSans-Italic.ttf'), new File(['x'], 'Pair.ttc')];
  Object.defineProperty(drop, 'dataTransfer', { value: { files, types: ['Files'] } });
  byLabel('Drop fonts here').dispatchEvent(drop);
  for (let round = 0; round < 6; round++) { await tick(); await Promise.resolve(); }
  flushSync();
  const [path, form] = mocks.api.post.mock.calls[0];
  expect(path).toBe('/api/fonts');
  expect(form.getAll('files').map((file) => file.name)).toEqual(['TestSans-Italic.ttf', 'Pair.ttc']);
  const report = document.querySelector('.report').textContent;
  expect(report).toContain('1 added');
  expect(report).toContain('1 already there');
  expect(report).toContain('1 skipped');
  expect(report).toContain('a font collection (.ttc) is not taken');
});

it('asks before removing a family, saying proofs set in it keep its name', async () => {
  await show();
  byLabel('Remove Test Sans').click();
  flushSync();
  expect(document.body.textContent).toContain('Its 2 faces leave your library.');
  expect(document.body.textContent).toContain('Proofs set in it keep its name');
  expect(mocks.api.post).not.toHaveBeenCalled();
  [...document.querySelectorAll('button')].find((node) => node.textContent.trim() === 'Remove').click();
  for (let round = 0; round < 4; round++) { await tick(); await Promise.resolve(); }
  flushSync();
  expect(mocks.api.post).toHaveBeenCalledWith('/api/fonts/remove', { families: ['own:test-sans'] });
  expect([...document.querySelectorAll('.family b')].map((node) => node.textContent)).toEqual(['Other Serif']);
});

it('says how to start when the library is empty', async () => {
  mocks.api.get.mockResolvedValueOnce({ families: [] });
  await show();
  expect(document.querySelectorAll('.family')).toHaveLength(0);
  expect(document.body.textContent).toContain('No fonts yet.');
});
