<script>
  /**
   * What the reading on screen can put on the wall, a button each. Pressed, one opens the box that
   * creates it; dragged onto the wall, it is let go where the new one stands.
   *
   * The reading gives them (`makes`: `[{ id, label, icon, title, disabled, on, apart, drops, run }]`) and
   * answers where one in the hand would land: `aim(id, x, y)` lights it and answers the words said
   * at the pointer, null where it cannot go, and `put(id, x, y)` puts it there. One without `drops` is
   * only pressed.
   */
  import { onDestroy } from 'svelte';
  import Icon from '../../../components/Icon.svelte';
  import { CLICK_SLOP } from '../../../lib/wall/camera.svelte.js';
  import { toast } from '../../../lib/state.svelte.js';

  let { canvas } = $props();

  const say = (error) => toast(error.message, 'danger');
  const doing = (go) => Promise.resolve().then(go).catch(say);
  /** The one in the hand: `{ one, x, y, words }`. */
  let load = $state.raw(null);
  let stop = null;
  let slid = false;

  function take(event, one) {
    slid = false;
    if (event.button || event.pointerType === 'touch' || one.disabled || !one.drops) return;
    const [x, y] = [event.clientX, event.clientY];
    const move = (e) => {
      if (!load && Math.hypot(e.clientX - x, e.clientY - y) < CLICK_SLOP) return;
      slid = true;
      load = { one, x: e.clientX, y: e.clientY, words: overWall(e) ? canvas.aim(one.id, e.clientX, e.clientY) : canvas.aim(null) ?? null };
    };
    const end = (e) => {
      stop();
      const put = load?.words && e.type === 'pointerup' ? { id: one.id, x: e.clientX, y: e.clientY } : null;
      load = null;
      canvas?.aim(null);
      if (put) void doing(() => canvas.put(put.id, put.x, put.y));
    };
    const key = (e) => {
      if (e.key !== 'Escape') return;
      e.preventDefault();
      e.stopPropagation();
      end(e);
    };
    const away = (e) => { if (slid) e.preventDefault(); };
    window.addEventListener('pointermove', move);
    window.addEventListener('pointerup', end);
    window.addEventListener('pointercancel', end);
    window.addEventListener('keydown', key, true);
    window.addEventListener('dragstart', away);
    stop = () => {
      stop = null;
      window.removeEventListener('pointermove', move);
      window.removeEventListener('pointerup', end);
      window.removeEventListener('pointercancel', end);
      window.removeEventListener('keydown', key, true);
      window.removeEventListener('dragstart', away);
    };
  }
  onDestroy(() => stop?.());
  /** Over the wall, and not over a panel of the room. */
  const overWall = (event) => {
    const under = document.elementFromPoint(event.clientX, event.clientY);
    return Boolean(under?.closest('[role="application"]')) && !under.closest('[data-over]');
  };
</script>

<div class="makes" role="toolbar" aria-label="Put on the wall">
  <div class="row">
    {#each canvas.makes as one (one.id)}
      {#if one.apart}<span class="rule"></span>{/if}
      <button type="button" class:on={one.on} aria-pressed={one.on ?? undefined} disabled={one.disabled} title={one.title} onpointerdown={(event) => take(event, one)} onclick={(event) => { if (!slid) void doing(() => one.run(event)); }}>
        <Icon name="plus" size={13} /><span>{one.label}</span>
      </button>
    {/each}
  </div>
  {#if canvas.whom}<span class="whom" dir="auto">{canvas.whom}</span>{/if}
</div>

{#if load}
  <div class="load" class:nowhere={!load.words} style:left="{load.x}px" style:top="{load.y}px" role="status">
    <span class="chip"><Icon name={load.one.icon} size={16} /><b>New {load.one.label.toLowerCase()}</b></span>
    {#if load.words}<span class="says">{load.words}</span>{/if}
  </div>
{/if}

<style>
  .makes { display: flex; align-items: center; gap: 10px; min-width: 0; pointer-events: none; }
  .row {
    display: flex;
    flex: 0 1 auto;
    align-items: center;
    min-width: 0;
    height: 36px;
    padding: 2px;
    overflow: auto hidden;
    border: 1px solid var(--border);
    border-radius: var(--r-md);
    background: color-mix(in srgb, var(--bg-1) 92%, transparent);
    box-shadow: var(--shadow-1);
    pointer-events: auto;
    scrollbar-width: none;
  }
  button {
    display: inline-flex;
    flex: none;
    align-items: center;
    gap: 5px;
    height: 30px;
    padding: 0 11px 0 8px;
    border-radius: var(--r-sm);
    color: var(--text-1);
    font-size: var(--fs-sm);
    font-weight: 500;
    white-space: nowrap;
    cursor: pointer;
    transition: background var(--motion-hover) var(--ease);
  }
  button :global(svg) { color: var(--accent); }
  button:hover:not(:disabled) { background: var(--bg-3); }
  button.on { background: var(--accent-soft); }
  button:disabled { opacity: 0.4; cursor: default; }
  .rule { flex: none; width: 1px; height: 18px; margin: 0 4px; background: var(--border); }
  .whom { overflow: hidden; color: var(--text-2); font-size: var(--fs-xs); text-overflow: ellipsis; text-shadow: 0 0 4px var(--bg-0); white-space: nowrap; }
  .load { position: fixed; z-index: 60; display: grid; justify-items: start; gap: 6px; pointer-events: none; transform: translate(-20px, -18px); }
  .chip { display: flex; align-items: center; gap: 8px; height: 38px; padding: 0 13px 0 10px; border: 1px dashed var(--accent); border-radius: var(--r-lg); background: var(--bg-2); box-shadow: var(--shadow-2); font-size: var(--fs-sm); white-space: nowrap; }
  .chip :global(svg) { color: var(--accent); }
  .nowhere .chip { border-color: var(--border-strong); opacity: 0.8; }
  .says { margin-inline-start: 34px; padding: 4px 9px; border-radius: var(--r-md); background: var(--accent); color: var(--accent-text); font-size: 12px; font-weight: 600; white-space: nowrap; }
  @container wall-room (max-width: 900px) {
    button { padding: 0 9px; }
    button > :global(svg) { display: none; }
  }
</style>
