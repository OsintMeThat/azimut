// @vitest-environment happy-dom
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { flushSync, mount, unmount } from 'svelte';

vi.mock('./state.svelte.js', () => {
  const caseState = $state({ current: null, rev: 0 });
  const uiState = $state({ tool: 'board' });
  return { caseState, uiState };
});

const { caseState, uiState } = await import('./state.svelte.js');
const { followCase } = await import('./caseFollow.svelte.js');
const { default: ToolHost } = await import('../components/ToolHost.svelte');

/**
 * A tool hidden behind another reads nothing again: its lists wait until it is back in
 * front, once however many writes went by, and not at all when none did.
 */

let reads;
const Probe = () => {
  const follow = followCase();
  $effect(() => {
    reads.push([follow.id, follow.rev]);
  });
};
let live;
const host = (component, props) => {
  live = mount(component, { target: document.body, props });
  flushSync();
  reads.length = 0;
};
const front = (tool) => {
  uiState.tool = tool;
  flushSync();
};
/** What a write does: the case read again, a new object with the same id, one revision on. */
const write = (id = 'a') => {
  caseState.current = { id };
  caseState.rev += 1;
  flushSync();
};

beforeEach(() => {
  reads = [];
  caseState.current = { id: 'a' };
  caseState.rev = 0;
  uiState.tool = 'board';
});
afterEach(() => unmount(live));

describe('the case as a tool follows it', () => {
  it('reads each write while it is in front', () => {
    host(ToolHost, { tool: 'board', component: Probe });
    write();
    write();
    expect(reads).toEqual([['a', 1], ['a', 2]]);
  });

  it('reads nothing while hidden, then once when it is back', () => {
    host(ToolHost, { tool: 'board', component: Probe });
    front('proof');
    write();
    write();
    write();
    expect(reads).toEqual([]);
    front('board');
    expect(reads).toEqual([['a', 3]]);
  });

  it('reads nothing on coming back when nothing was written', () => {
    host(ToolHost, { tool: 'board', component: Probe });
    front('proof');
    front('board');
    expect(reads).toEqual([]);
  });

  it('never holds another case back', () => {
    host(ToolHost, { tool: 'board', component: Probe });
    front('proof');
    write('b');
    expect(reads).toEqual([['b', 1]]);
    caseState.current = null;
    flushSync();
    expect(reads.at(-1)[0]).toBe(undefined);
  });

  it('holds nothing outside a tool: the sidebar, a window of its own', () => {
    host(Probe, {});
    front('proof');
    write();
    expect(reads).toEqual([['a', 1]]);
  });
});
