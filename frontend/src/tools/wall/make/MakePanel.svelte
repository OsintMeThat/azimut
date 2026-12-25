<script>
  /**
   * What the box that creates stands in: a panel of the room, never a menu, since the wall is
   * pressed under it to say where the new one goes. Docked at the left, where the wall keeps clear
   * of it, or beside what opened it.
   */
  import { onMount } from 'svelte';

  let {
    label,
    /** The box in the window it stands beside, `{ left, top, right }`; null to dock it. */
    beside = null,
    onclose, children,
  } = $props();

  let node = $state();
  let at = $state.raw(null);
  const AIR = 12;
  const clamp = (value, low, high) => Math.max(low, Math.min(high, value));
  function place() {
    if (!beside || !node) return void (at = null);
    const room = node.offsetParent?.getBoundingClientRect();
    if (!room) return;
    const [w, h] = [node.offsetWidth, node.offsetHeight];
    const top = parseFloat(getComputedStyle(node).getPropertyValue('--wall-top')) || AIR;
    let x = beside.right - room.left + 14;
    if (x + w > room.width - AIR) x = beside.left - room.left - w - 14;
    at = { x: clamp(x, AIR, Math.max(AIR, room.width - w - AIR)), y: clamp(beside.top - room.top, top, Math.max(top, room.height - h - AIR)) };
  }
  $effect(() => {
    void beside;
    place();
  });
  // it grows and shrinks with what it asks: its foot stays in the room
  onMount(() => {
    const sizes = typeof ResizeObserver === 'undefined' ? null : new ResizeObserver(place);
    sizes?.observe(node);
    return () => sizes?.disconnect();
  });
</script>

<!-- svelte-ignore a11y_no_noninteractive_element_interactions -->
<div class="panel" role="dialog" aria-label={label} tabindex="-1" data-over={beside ? null : 'left'} bind:this={node} style:left={at ? `${at.x}px` : null} style:top={at ? `${at.y}px` : null}
  onpointerdown={(event) => event.stopPropagation()} onkeydown={(event) => {
    if (event.key !== 'Escape' || event.defaultPrevented) return;
    event.preventDefault();
    event.stopPropagation();
    onclose();
  }}>
  {@render children()}
</div>

<style>
  .panel {
    position: absolute;
    z-index: 28;
    top: var(--wall-top, 12px);
    left: 12px;
    display: flex;
    flex-direction: column;
    width: min(344px, calc(100% - 24px));
    max-height: calc(100% - var(--wall-top, 12px) - 12px);
    overflow: hidden auto;
    border: 1px solid var(--border-strong);
    border-radius: var(--r-lg);
    background: var(--bg-1);
    box-shadow: var(--shadow-2);
    color: var(--text-1);
    outline: none;
    scrollbar-width: thin;
    animation: motion-pop-in var(--motion-pop) var(--ease-out) backwards;
  }
</style>
