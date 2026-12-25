<script>
  /**
   * Two versions of one picture, side by side; a press on one keeps it. **Look closer** shows
   * them one over the other at the same place, full window, where a small difference is seen by
   * going from one to the other.
   */
  import { portal } from '../../lib/fullscreen.js';
  import { isTopOverlay, joinOverlays } from '../../lib/overlayStack.js';
  import KeepBoth from './KeepBoth.svelte';

  let { mine, theirs, name = '', who, answer = '', both = false, onanswer } = $props();

  const SIDES = ['mine', 'theirs'];
  const urls = $derived({ mine, theirs });
  let closer = $state(''); // the side looked at in the full window, or ''
  let missing = $state({});

  const self = {};
  $effect(() => (closer ? joinOverlays(self, () => (closer = '')) : undefined));

  function onkeydown(event) {
    if (!closer || !isTopOverlay(self)) return;
    if (event.key === 'Escape') closer = '';
    else if (event.key === 'ArrowLeft' || event.key === 'ArrowRight') closer = closer === 'mine' ? 'theirs' : 'mine';
    else return;
    event.preventDefault();
    event.stopImmediatePropagation();
  }
  const focus = (node) => node.focus();
</script>

<svelte:window onkeydowncapture={onkeydown} />

<div class="pair">
  {#each SIDES as side (side)}
    <button class="picture" class:on={answer === side} class:no={Boolean(answer) && answer !== side} aria-pressed={answer === side}
            title="Keep this one" onclick={() => onanswer?.(side)}>
      <small>{who[side]}</small>
      {#if missing[side]}<span class="none">This picture cannot be shown.</span>
      {:else}<img src={urls[side]} alt="{who[side]}: {name}" onerror={() => (missing[side] = true)} />{/if}
    </button>
  {/each}
</div>
<div class="under">
  <button class="look" title="See them one over the other, full window" onclick={() => (closer = 'mine')}>Look closer</button>
  {#if both}<KeepBoth {answer} {onanswer} />{/if}
</div>

{#if closer}
  <!-- svelte-ignore a11y_click_events_have_key_events -->
  <div class="over dark-surface" role="dialog" aria-modal="true" aria-label={name} tabindex="-1" use:portal use:focus onclick={() => (closer = '')}>
    {#each SIDES as side (side)}<img class:shown={closer === side} src={urls[side]} alt="{who[side]}: {name}" />{/each}
    <!-- svelte-ignore a11y_no_static_element_interactions -->
    <div class="sides" onclick={(event) => event.stopPropagation()}>
      {#each SIDES as side (side)}
        <button class:on={closer === side} aria-pressed={closer === side} title="Show this one, or press an arrow key" onclick={() => (closer = side)}>{who[side]}</button>
      {/each}
      <button class="close" title="Go back to the question" onclick={() => (closer = '')}>Close</button>
    </div>
  </div>
{/if}

<style>
  /* as tall as its pictures, and no taller than what is left of the window */
  .pair { display: grid; flex: 0 1 auto; grid-template: minmax(0, 1fr) / repeat(2, minmax(0, 1fr)); gap: 14px; min-height: 160px; }
  .picture { display: flex; flex-direction: column; gap: 7px; min-width: 0; min-height: 0; text-align: left; }
  .picture img { flex: 0 1 auto; width: 100%; min-height: 0; object-fit: contain; object-position: 0 0; }
  .none { color: var(--text-2); font-size: var(--fs-sm); }
  .picture:hover small { color: var(--text-1); }
  .picture:focus-visible { outline: 2px solid var(--accent); outline-offset: 4px; }
  small { flex: none; overflow: hidden; color: var(--text-2); font-size: var(--fs-sm); text-overflow: ellipsis; white-space: nowrap; }
  .on small, .on:hover small { color: var(--picked, var(--accent)); font-weight: 600; }
  .no img { opacity: 0.35; }
  .under { display: flex; gap: 24px; }
  .look { margin-top: 12px; padding: 4px 0; color: var(--text-2); font-size: var(--fs-sm); text-decoration: underline;
    text-decoration-color: var(--border-strong); text-underline-offset: 4px; }
  .look:hover { color: var(--text-1); }
  .look:focus-visible { outline: 2px solid var(--accent); outline-offset: 3px; }

  /* over the top bar (1200) too: the pictures take the whole window */
  .over { position: fixed; inset: 0; z-index: 1250; background: #0c0c0c; }
  .over:focus { outline: none; }
  .over img { position: absolute; inset: 24px 24px 64px; width: calc(100% - 48px); height: calc(100% - 88px); object-fit: contain; visibility: hidden; }
  .over img.shown { visibility: visible; }
  .sides { position: absolute; right: 0; bottom: 0; left: 0; display: flex; justify-content: center; gap: 26px; padding: 16px 24px; }
  .sides button { padding: 4px 2px; color: #a9a9a9; font-size: var(--fs-md); }
  .sides button:hover { color: #fff; }
  .sides button.on { color: #fff; font-weight: 600; }
  .sides .close { position: absolute; right: 24px; }
</style>
