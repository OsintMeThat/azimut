<script>
  /**
   * The bar over the photo and its plan, one for both: where the photo was taken from (from the ground,
   * from above for a drone's frame, or no camera at all for a pattern of things that stand together), the tools (Point, Line, Outline, Horizon, each its key), the magnet
   * that lays a stroke on the picture's edges, undo and redo. A tool out draws on the photo and on the plan
   * alike; pressing it again puts it away. Its words fold into icons in a narrow column, the titles still
   * saying them.
   */
  import Icon from '../../components/Icon.svelte';
  import Seg from './Seg.svelte';
  import { TOOLS } from '../../lib/landmarks/draw.js';
  import { traceTarget } from '../../lib/landmarks/trace.js';

  let {
    /** The search (state.svelte.js). */
    search,
    /** The open case, which a picture is read from. */
    caseId = null,
  } = $props();

  let width = $state(0);
  const has = $derived(Boolean(search.picture));
  const above = $derived(search.mode === 'above');
  /** A pattern is listed, not drawn: no tools. */
  const pattern = $derived(search.mode === 'pattern');
  /** Only a picture in the case can be read by the app: the magnet's edges, the wand, the horizon found. */
  const traceable = $derived(Boolean(traceTarget(caseId, search.picture)));
  /** The file says a drone took it: the switch says so until it is followed. */
  const droneFile = $derived(Boolean(search.aboveMeta?.suggest && Object.keys(search.aboveMeta.suggest).length));

  // words while they fit: the tools' first (from about 520 px), the mode's once both fit (about 720 px)
  const toolsCompact = $derived(width > 0 && width < 520);
  const modeCompact = $derived(width > 0 && width < 720);

  const modes = $derived([
    // a mode is open with no photo yet: its pane then asks for one
    { id: 'ground', label: 'From the ground', short: 'Ground', icon: 'user', title: 'A photo taken on the ground: its clues are read through the horizon' },
    {
      id: 'above',
      label: 'From above',
      short: 'Above',
      icon: 'plane',
      title: droneFile && !above ? 'The file says a drone took it: read it from above' : 'A drone’s or an aircraft’s frame, traced as a map',
    },
    { id: 'pattern', label: 'Pattern', short: 'Pattern', icon: 'grid', title: 'What stands together, no camera needed' },
  ]);
  // from above everything is traced: nothing stands alone to click
  const tools = $derived(
    TOOLS.filter((tool) => !(above && tool.id === 'point')).map((tool) => ({ id: tool.id, label: tool.label, icon: tool.icon, title: tool.title, disabled: !has }))
  );
  const magnetOn = $derived(traceable && search.magnet);
</script>

<div class="lm-drawbar" bind:clientWidth={width} role="toolbar" aria-label="Draw on the photo and the plan">
  <div class="lm-drawbar-mode" class:told={droneFile && !above && has}>
    <Seg
      label="Where it was taken from"
      tone="raised"
      compact={modeCompact}
      options={modes}
      on={(id) => search.mode === id}
      onpick={(id) => search.setMode(id)}
    />
  </div>
  <span class="lm-drawbar-sep" aria-hidden="true"></span>
  {#if !pattern}
    <Seg label="Tools" compact={toolsCompact} options={tools} on={(id) => search.tool === id} onpick={(id) => search.setTool(search.tool === id ? null : id)} />
    <span class="lm-drawbar-sep" aria-hidden="true"></span>
    <!-- a modifier, not a tool: a quiet toggle, outlined in the accent only while on -->
    <button
      type="button"
      class="lm-drawbar-icon lm-drawbar-toggle"
      class:on={magnetOn}
      aria-pressed={magnetOn}
      disabled={!has || !traceable}
      title={!traceable ? 'Only a picture in the case snaps to its edges' : magnetOn ? 'Snap to the edges in the picture (M, Alt: draw as is)' : 'Strokes stay where drawn (M)'}
      aria-label="Snap to the edges in the picture"
      onclick={() => search.setMagnet(!search.magnet)}><Icon name="magnet" size={14} /></button
    >
  {/if}
  <button type="button" class="lm-drawbar-icon" disabled={!search.canUndo} title="Take the last edit back (Ctrl+Z)" aria-label="Undo" onclick={() => search.undo()}><Icon name="undo" size={14} /></button>
  <button type="button" class="lm-drawbar-icon" disabled={!search.canRedo} title="Do it again (Ctrl+Shift+Z)" aria-label="Redo" onclick={() => search.redo()}><Icon name="redo" size={14} /></button>
</div>

<style>
  .lm-drawbar {
    display: flex;
    flex: none;
    align-items: center;
    gap: 6px;
    min-width: 0;
    height: 42px;
    padding: 0 8px;
    border-bottom: 1px solid var(--border);
    background: var(--bg-1);
    overflow: hidden;
  }
  .lm-drawbar-sep {
    flex: none;
    width: 1px;
    height: 18px;
    margin: 0 2px;
    background: var(--border);
  }
  .lm-drawbar-mode {
    flex: none;
    border-radius: var(--r-lg);
  }
  /* the file says a drone took it: the switch is ringed until it is followed */
  .lm-drawbar-mode.told {
    box-shadow: 0 0 0 1px color-mix(in srgb, var(--accent) 60%, transparent);
  }
  .lm-drawbar-icon {
    display: grid;
    flex: none;
    place-items: center;
    width: 30px;
    height: 30px;
    border: none;
    border-radius: var(--r-md);
    background: transparent;
    color: var(--text-2);
    cursor: pointer;
    transition:
      background var(--motion-hover) var(--ease),
      color var(--motion-hover) var(--ease);
  }
  .lm-drawbar-icon:hover:not(:disabled) {
    color: var(--text-1);
    background: color-mix(in srgb, var(--text-1) 7%, transparent);
  }
  .lm-drawbar-icon.on {
    color: var(--accent);
    background: var(--accent-soft);
  }
  .lm-drawbar-toggle.on {
    background: transparent;
    box-shadow: inset 0 0 0 1px color-mix(in srgb, var(--accent) 55%, transparent);
  }
  .lm-drawbar-icon:disabled {
    opacity: 0.4;
    cursor: default;
  }
  .lm-drawbar-icon:focus-visible {
    outline: none;
    box-shadow: inset 0 0 0 2px var(--accent);
  }
</style>
