// @vitest-environment happy-dom
/**
 * The controls a plugin can point at (`host.anchors()`) and the ring it lights on one
 * (`host.spotlight()`): which tool opens, what is said beside the control, and why when
 * nothing was lit. The host's own side is in host.test.js.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { PAGES } from '../guide.js';
import { joinOverlays } from '../overlayStack.js';
import { pointing, stopPointing } from '../showInApp.svelte.js';
import { uiState } from '../state.svelte.js';
import { TOOL_LABELS } from '../workspaces.js';
import { pluginAnchors, spotlight } from './spotlight.js';

/** A control as the guide anchors it, drawn on screen (happy-dom lays out nothing). */
function control(anchor, { left = 20, width = 60 } = {}) {
  const element = document.createElement('button');
  element.dataset.guide = anchor;
  element.getBoundingClientRect = () => ({ left, top: 20, width, height: 24, right: left + width, bottom: 44 });
  document.body.append(element);
  return element;
}

/** An ask, and the 3 s it has to light the control. */
async function asked(ask, options) {
  const answer = spotlight(ask, options);
  await vi.advanceTimersByTimeAsync(3500);
  return answer;
}

beforeEach(() => {
  vi.useFakeTimers();
  Object.assign(uiState, { tool: 'overview', guide: null, settingsTab: null });
  uiState.toasts.splice(0);
});

afterEach(() => {
  stopPointing();
  vi.useRealTimers();
  document.body.innerHTML = '';
});

describe('the anchors', () => {
  it('are the controls the guide names, each on a tool the app has or on none', () => {
    const rows = pluginAnchors();
    const named = new Set(Object.values(PAGES).flatMap(({ marks = [] }) => marks.map((mark) => mark.anchor)));
    expect(rows.length).toBeGreaterThan(50);
    for (const row of rows) {
      expect(Object.keys(row)).toEqual(['anchor', 'tool', 'label']);
      expect(named.has(row.anchor)).toBe(true);
      expect(row.label).not.toBe('');
      expect(row.tool === null || Object.hasOwn(TOOL_LABELS, row.tool)).toBe(true);
    }
    // once a tool, however many of its pictures show it
    expect(new Set(rows.map((row) => `${row.tool} ${row.anchor}`)).size).toBe(rows.length);
  });
});

describe('the spotlight', () => {
  it('lights a control of the top bar or the rail without leaving the tool on screen', async () => {
    uiState.tool = 'notebook';
    const lit = control('start.goto');
    expect(await asked({ anchor: 'start.goto', text: 'Type a place here' })).toEqual({ shown: true });
    expect(uiState.tool).toBe('notebook');
    expect(pointing.at).toEqual({ element: lit, label: 'Type a place here' });
  });

  it('stays on the tool on screen when the anchor is one of its own too', async () => {
    const tools = pluginAnchors().filter((row) => row.anchor === 'map.layers').map((row) => row.tool);
    control('map.layers');
    uiState.tool = tools.at(-1);
    await asked({ anchor: 'map.layers' });
    expect(uiState.tool).toBe(tools.at(-1));
    uiState.tool = 'overview';
    await asked({ anchor: 'map.layers' });
    expect(uiState.tool).toBe(tools[0]);
  });

  it('opens Settings on the section a control stands in', async () => {
    const section = Object.keys(PAGES).find((page) => page.startsWith('settings-') && PAGES[page].marks?.length);
    const { anchor } = PAGES[section].marks[0];
    control(anchor);
    expect(await asked({ anchor })).toEqual({ shown: true });
    expect(uiState.tool).toBe('settings');
    expect(uiState.settingsTab).toBe(section.slice('settings-'.length));
  });

  it('says the control\'s own name when given no words, and cuts an essay short', async () => {
    const { label } = pluginAnchors().find((row) => row.anchor === 'sat.search');
    control('sat.search');
    await asked({ anchor: 'sat.search' });
    expect(pointing.at.label).toBe(label);
    await asked({ anchor: 'sat.search', text: ` ${'a'.repeat(500)} ` });
    expect(pointing.at.label).toBe('a'.repeat(200));
  });

  it('looks on the screen as it is for an anchor the list does not name', async () => {
    const lit = control('hello.corner');
    expect(await asked({ anchor: 'hello.corner', text: 'Here' })).toEqual({ shown: true });
    expect(uiState.tool).toBe('overview');
    expect(pointing.at.element).toBe(lit);
  });

  it('says why nothing was lit', async () => {
    expect(await spotlight('sat.search')).toEqual({ shown: false, reason: 'spotlight takes { anchor, text }, or null to clear it' });
    expect(await spotlight({ anchor: 4 })).toEqual({ shown: false, reason: 'an anchor, as host.anchors() lists them' });
    expect(uiState.tool).toBe('overview');
    // the control is not drawn: nothing is toasted either, the plugin says it its own way
    expect((await asked({ anchor: 'sat.search' })).reason).toMatch(/^sat\.search is not on screen/);
    expect(uiState.toasts).toEqual([]);
    control('sat.search');
    const leave = joinOverlays({});
    expect(await asked({ anchor: 'sat.search' })).toEqual({ shown: false, reason: 'a dialog is open over the app' });
    leave();
    const left = spotlight({ anchor: 'sat.search' });
    uiState.tool = 'media';
    await vi.advanceTimersByTimeAsync(3500);
    expect(await left).toEqual({ shown: false, reason: 'the analyst went to another tool' });
  });

  it('puts out the one lit, and lets go of one still being looked for', async () => {
    control('start.goto');
    await asked({ anchor: 'start.goto' });
    expect(await spotlight(null)).toEqual({ shown: false });
    expect(pointing.at).toBeNull();
    const looking = spotlight({ anchor: 'start.goto' });
    await spotlight(null);
    await vi.advanceTimersByTimeAsync(3500);
    expect(await looking).toEqual({ shown: false, reason: 'another spotlight, or null, came before it was lit' });
    expect(pointing.at).toBeNull();
  });

  it('gives way to a later one', async () => {
    const second = control('sat.search');
    control('start.goto', { left: 200 });
    const first = spotlight({ anchor: 'start.goto' });
    expect(await asked({ anchor: 'sat.search', text: 'This one' })).toEqual({ shown: true });
    expect(await first).toEqual({ shown: false, reason: 'another spotlight, or null, came before it was lit' });
    expect(pointing.at).toEqual({ element: second, label: 'This one' });
  });

  it('tells the host before the app moves, and again once lit, for the scroll to the control', async () => {
    control('sat.search');
    const seen = [];
    await asked({ anchor: 'sat.search' }, { moved: () => seen.push(uiState.tool) });
    expect(seen).toEqual(['overview', 'satellite']);
    // a refused ask moves nothing
    await spotlight({}, { moved: () => seen.push('refused') });
    expect(seen).toHaveLength(2);
  });

  it('answers a move that fails instead of throwing', async () => {
    const answer = await spotlight({ anchor: 'sat.search' }, { moved: () => { throw new Error('no way there'); } });
    expect(answer).toEqual({ shown: false, reason: 'no way there' });
  });

  it('closes the guide, as the guide\'s own pointer does', async () => {
    uiState.guide = { at: 'satellite' };
    control('sat.search');
    await asked({ anchor: 'sat.search' });
    expect(uiState.guide).toBeNull();
  });
});
