<script>
  /**
   * The drawing tools, one set for the photo and the plan: Point, Line, Outline, and Horizon on the
   * photo alone. One tool is out at a time; pressing the one out puts it away. Beside them, the smart
   * drawing (strokes straightened and squared as they are drawn, Alt for once), on the photo the magnet
   * (a stroke laid on the edges the picture shows, for a picture in the case), and undo, redo.
   */
  import Icon from '../../components/Icon.svelte';
  import { TOOLS } from '../../lib/landmarks/draw.js';

  let {
    /** The search (state.svelte.js). */
    search,
    /** Where the bar sits: 'photo' offers the horizon and the magnet too, and names its tools. */
    surface = 'photo',
    /** Whether the picture can be traced: a file of the case. */
    traceable = false,
  } = $props();

  // from above everything is traced: nothing stands alone to click
  const tools = $derived(TOOLS.filter((tool) => (surface === 'photo' || !tool.photo) && !(search.mode === 'above' && tool.id === 'point')));
  const named = $derived(surface === 'photo');
</script>

<div class="dt" role="toolbar" aria-label="Draw on the {surface}">
  {#each tools as tool (tool.id)}
    {@const on = search.tool === tool.id}
    <button
      type="button"
      class:on
      aria-pressed={on}
      title={tool.title}
      aria-label={tool.label}
      disabled={!search.picture && surface === 'photo'}
      onclick={() => search.setTool(on ? null : tool.id)}
    >
      <Icon name={tool.icon} size={14} />{#if named}<span>{tool.label}</span>{/if}
    </button>
  {/each}
  <span class="dt-sep" aria-hidden="true"></span>
  <button
    type="button"
    class:on={search.smart}
    aria-pressed={search.smart}
    title={search.smart ? 'Smart drawing is on: lines straighten, buildings square (Alt for once)' : 'Smart drawing is off: strokes stay as drawn (Alt for once)'}
    aria-label="Smart drawing"
    onclick={() => search.setSmart(!search.smart)}><Icon name="wand" size={14} /></button
  >
  {#if surface === 'photo'}
    {@const on = traceable && search.magnet}
    <button
      type="button"
      class:on
      aria-pressed={on}
      disabled={!traceable}
      title={!traceable ? 'Only a picture in the case snaps to its edges' : on ? 'Snap to the edges in the picture (M, Alt: draw as is)' : 'Strokes stay where drawn (M)'}
      aria-label="Snap to the edges in the picture"
      onclick={() => search.setMagnet(!search.magnet)}><Icon name="magnet" size={14} /></button
    >
  {/if}
  <span class="dt-sep" aria-hidden="true"></span>
  <button type="button" disabled={!search.canUndo} title="Take the last edit back (Ctrl+Z)" aria-label="Undo" onclick={() => search.undo()}><Icon name="undo" size={14} /></button>
  <button type="button" disabled={!search.canRedo} title="Do it again (Ctrl+Shift+Z)" aria-label="Redo" onclick={() => search.redo()}><Icon name="redo" size={14} /></button>
</div>

<style>
  .dt {
    display: inline-flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 2px;
    padding: 3px;
    border-radius: var(--r-md);
    background: color-mix(in srgb, var(--bg-1) 90%, transparent);
    box-shadow: 0 0 0 1px var(--border);
    pointer-events: auto;
  }
  .dt button {
    display: inline-flex;
    align-items: center;
    gap: 6px;
    height: 28px;
    padding: 0 9px;
    border: none;
    border-radius: var(--r-sm);
    background: transparent;
    color: var(--text-2);
    font: inherit;
    font-size: var(--fs-xs);
    cursor: pointer;
    transition:
      background var(--motion-hover) var(--ease),
      color var(--motion-hover) var(--ease);
  }
  .dt button:hover:not(:disabled) {
    color: var(--text-1);
    background: color-mix(in srgb, var(--text-1) 7%, transparent);
  }
  .dt button.on {
    color: var(--accent);
    background: var(--accent-soft);
  }
  .dt button:disabled {
    opacity: 0.4;
    cursor: default;
  }
  .dt-sep {
    width: 1px;
    height: 18px;
    margin: 0 3px;
    background: var(--border);
  }
</style>
