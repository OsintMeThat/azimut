<script>
  /**
   * The bar over the photo and its plan: what the search reads (the ground seen from above, or a pattern
   * of things that stand together, no camera), and for the first, what the picture is: a photo taken on
   * the ground, whose plan is drawn on the sheet from memory, or a drone's frame, traced as the map it is.
   * Then the tools (Point, Line, Outline, and for a frame its Horizon, each its key), the magnet that lays
   * a stroke on a frame's edges, undo and redo. Its words fold into icons in a narrow column, the titles
   * still saying them.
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
  const frame = $derived(search.mode === 'above');
  /** The sheet: a ground photo's plan, drawn from memory. */
  const sheet = $derived(search.mode === 'ground');
  /** A pattern is listed, not drawn: no tools. */
  const pattern = $derived(search.mode === 'pattern');
  /** Only a picture in the case can be read by the app: the magnet's edges, the wand, the horizon found. */
  const traceable = $derived(Boolean(traceTarget(caseId, search.picture)));
  /** The file says a drone took it: the switch says so until it is followed. */
  const droneFile = $derived(Boolean(search.aboveMeta?.suggest && Object.keys(search.aboveMeta.suggest).length));

  // words while they fit: the tools' first, then the picture's
  const toolsCompact = $derived(width > 0 && width < 640);
  const spare = $derived(!(width > 0 && width < 560));

  const MODES = [
    { id: 'plan', label: 'From above', title: 'Draw the ground as seen from above, and find it on the map' },
    { id: 'pattern', label: 'Pattern', title: 'What stands together, no camera needed' },
  ];
  const TAKEN = $derived([
    { id: 'ground', label: 'Ground photo', short: 'Photo', icon: 'image', title: 'A photo taken on the ground: draw what it shows as it lies seen from above, on a sheet in metres' },
    {
      id: 'above',
      label: 'Drone frame',
      short: 'Drone',
      icon: 'plane',
      title: droneFile && !frame ? 'The file says a drone took it: trace the frame itself' : 'A frame from a drone or an aircraft: trace it as the map it is',
    },
  ]);
  /** The picture's kind the analyst had last, which From above goes back to. */
  let taken = $state('ground');
  $effect(() => {
    if (search.mode !== 'pattern') taken = search.mode;
  });
  const tools = $derived(
    TOOLS.filter((tool) => !(frame && tool.id === 'point') && !(sheet && tool.id === 'horizon')).map((tool) => ({
      id: tool.id, label: tool.label, icon: tool.icon, title: tool.title,
      // the sheet is drawn on with or without a photo beside it
      disabled: !has && !sheet,
    }))
  );
  const magnetOn = $derived(traceable && search.magnet);
</script>

<div class="lm-drawbar" bind:clientWidth={width} role="toolbar" aria-label="Draw on the photo and the plan">
  <Seg
    label="What to search by"
    tone="raised"
    options={MODES}
    on={(id) => (id === 'pattern') === pattern}
    onpick={(id) => search.setMode(id === 'pattern' ? 'pattern' : taken)}
  />
  {#if !pattern}
    <div class="lm-drawbar-mode" class:told={droneFile && !frame && has}>
      <Seg label="What the picture is" options={spare ? TAKEN : TAKEN.map(({ icon, ...one }) => one)} on={(id) => search.mode === id} onpick={(id) => search.setMode(id)} />
    </div>
    <span class="lm-drawbar-sep" aria-hidden="true"></span>
    <Seg label="Tools" compact={toolsCompact} options={tools} on={(id) => search.tool === id} onpick={(id) => search.setTool(search.tool === id ? null : id)} />
    <span class="lm-drawbar-sep" aria-hidden="true"></span>
    {#if frame}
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
