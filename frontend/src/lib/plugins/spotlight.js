/**
 * A plugin's finger on the app's own controls (`host.anchors()`, `host.spotlight()`).
 *
 * The anchors are the controls the pictured guide names on each tool's page, by the
 * `data-guide` its pictures are measured by (lib/guide.js), so they stay as stable as
 * the guide's own frames: a control that loses its anchor fails the guide's tests.
 * A spotlight lights one with the ring and the word the guide's "Show me in the app"
 * draws (lib/showInApp.svelte.js, components/Coachmark.svelte), after opening the tool
 * it is on, as the app's own navigation does, so Back returns. Nothing is pressed: the
 * ring takes no press, and goes at a press, at Escape or after a few seconds.
 */
import { PAGES } from '../guide.js';
import { closeUnderPlugins, dialogOpen } from '../overlayStack.js';
import { showInApp, stopPointing } from '../showInApp.svelte.js';
import { uiState } from '../state.svelte.js';
import { TOOL_LABELS } from '../workspaces.js';

const TEXT_MAX = 200;

/** Settings sections by the guide's page for each (Settings.svelte). */
function settingsSection(page) {
  if (page === 'settings') return 'general';
  if (page === 'extension') return 'extension';
  return page.startsWith('settings-') ? page.slice('settings-'.length) : null;
}

let listed = null;

/**
 * `[{ anchor, tool, label, settings? }]`: the start page's controls, which every tool
 * shows (`tool` null), each tool's, and each Settings section's. One anchor on two tools
 * (the layers of Compare and Detect) is listed on each.
 */
function anchorRows() {
  if (listed) return listed;
  const rows = [];
  const seen = new Set();
  const add = (anchor, tool, label, settings = null) => {
    const key = `${anchor}\u0000${tool}`;
    if (!anchor || seen.has(key)) return;
    seen.add(key);
    rows.push({ anchor, tool, label: label ?? '', ...(settings ? { settings } : {}) });
  };
  for (const [page, { marks = [] }] of Object.entries(PAGES)) {
    const section = settingsSection(page);
    let tool;
    if (page === 'start') tool = null;
    else if (section) tool = 'settings';
    else if (Object.hasOwn(TOOL_LABELS, page) && page !== 'settings') tool = page;
    else continue; // the extension's own panel, outside the app
    for (const mark of marks) add(mark.anchor, tool, mark.title, section);
  }
  listed = rows;
  return rows;
}

/** What `host.anchors()` answers: fresh rows, `{ anchor, tool, label }`. */
export function pluginAnchors() {
  return anchorRows().map(({ anchor, tool, label }) => ({ anchor, tool, label }));
}

const no = (reason) => ({ shown: false, reason });

/** Counts the asks, so one that a later ask or a null took over says so. */
let asks = 0;

/**
 * Light `anchor`, named `text` (its guide title when none), after opening its tool:
 * the one on screen when it lists that anchor, else the first that does. An anchor the
 * list does not name is looked for on the screen as it is. Null clears what is lit.
 * Answers `{ shown, reason? }` once the control is lit or given up on (3 s), and never
 * throws. `moved` is told before the app moves.
 */
export async function spotlight(ask, { moved = () => {} } = {}) {
  try {
    if (ask === null || ask === undefined) {
      asks += 1;
      stopPointing();
      return { shown: false };
    }
    if (typeof ask !== 'object') return no('spotlight takes { anchor, text }, or null to clear it');
    const anchor = typeof ask.anchor === 'string' ? ask.anchor.trim() : '';
    if (!anchor) return no('an anchor, as host.anchors() lists them');
    const rows = anchorRows().filter((row) => row.anchor === anchor);
    const row = rows.find((one) => one.tool === uiState.tool) ?? rows[0] ?? null;
    const said = typeof ask.text === 'string' ? ask.text.trim().slice(0, TEXT_MAX) : '';
    if (dialogOpen()) return no('a dialog is open over the app');
    const mine = ++asks;
    moved();
    closeUnderPlugins(); // a file shown for a plugin covers what it lights next
    const lit = await showInApp({
      tool: row?.tool ?? null,
      anchor,
      label: said || row?.label || '',
      ...(row?.settings ? { settings: row.settings } : {}),
    });
    if (lit) {
      moved();
      return { shown: true };
    }
    if (mine !== asks) return no('another spotlight, or null, came before it was lit');
    if (dialogOpen()) return no('a dialog is open over the app');
    if (row?.tool && uiState.tool !== row.tool) return no('the analyst went to another tool');
    return no(`${anchor} is not on screen: a panel or a tab it is in may be closed`);
  } catch (error) {
    return no(error?.message || String(error));
  }
}
