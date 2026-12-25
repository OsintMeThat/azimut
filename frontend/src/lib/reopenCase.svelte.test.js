// @vitest-environment happy-dom
import { flushSync } from 'svelte';
import { expect, it, vi } from 'vitest';

const get = vi.fn(async (path) => (path === '/api/cases/case-a' ? { id: 'case-a', name: 'Saltmere' } : []));
vi.mock('./api.js', () => ({ api: { get } }));
const { caseState, reopenCase, uiState } = await import('./state.svelte.js');

it('has every tool let go of the case before it is back with what replaced it', async () => {
  caseState.current = { id: 'case-a', name: 'Before' };
  const seen = [];
  const stop = $effect.root(() => {
    $effect(() => {
      seen.push(caseState.current?.id ?? null);
    });
  });
  flushSync();
  const rev = caseState.rev;
  uiState.openProof = 'quay';
  expect(await reopenCase()).toBe(true);
  flushSync();
  expect(seen).toEqual(['case-a', null, 'case-a']);
  expect(caseState.current.name).toBe('Saltmere');
  expect(caseState.rev).toBe(rev + 1);
  expect(uiState.openProof).toBeNull();
  stop();
});

it('leaves the case alone when it cannot be read, or when none is open', async () => {
  caseState.current = { id: 'case-b', name: 'Gone' };
  get.mockRejectedValueOnce(new Error('no'));
  await expect(reopenCase()).rejects.toThrow('no');
  expect(caseState.current.id).toBe('case-b');
  caseState.current = null;
  expect(await reopenCase()).toBe(false);
});
