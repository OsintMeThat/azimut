<script>
  /**
   * The tip card, under Tip in the top bar (lib/supportAsk.svelte.js says when it
   * comes). It blocks nothing and takes no focus, so the work goes on beside it.
   * Support opens Ko-fi on its own link and thanks; Later or Escape sends it home,
   * and so does leaving it alone.
   */
  import { scale } from 'svelte/transition';
  import { backOut, cubicIn } from 'svelte/easing';
  import Icon from './Icon.svelte';
  import { KOFI_URL } from '../lib/support.js';
  import { ARM_MS, STAY_MS } from '../lib/supportAsk.js';
  import { overlayHoldsKeys } from '../lib/overlayStack.js';

  let { thanked = false, kofi = KOFI_URL, onsupport, onlater } = $props();

  const still = globalThis.matchMedia?.('(prefers-reduced-motion: reduce)')?.matches === true;

  // A press meant for a button the card comes down on goes through to it.
  let armed = $state(false);
  $effect(() => {
    const timer = setTimeout(() => (armed = true), ARM_MS);
    return () => clearTimeout(timer);
  });

  // Left alone it goes home by itself, but never from under the pointer or the keyboard.
  let pointed = $state(false);
  let focused = $state(false);
  $effect(() => {
    if (thanked || pointed || focused) return;
    const timer = setTimeout(() => onlater(), STAY_MS);
    return () => clearTimeout(timer);
  });

  // Escape is Later, unless a dialog opened since holds the keyboard: that press is its own.
  function onkeydown(event) {
    if (event.key === 'Escape' && !overlayHoldsKeys()) onlater();
  }
</script>

<svelte:window {onkeydown} />

<div
  class="support-ask"
  class:armed
  role="dialog"
  aria-labelledby="support-ask-title"
  tabindex="-1"
  onpointerenter={() => (pointed = true)}
  onpointerleave={() => (pointed = false)}
  onfocusin={() => (focused = true)}
  onfocusout={() => (focused = false)}
  in:scale={{ start: 0.35, duration: still ? 0 : 420, easing: backOut }}
  out:scale={{ start: 0.08, duration: still ? 0 : 360, easing: cubicIn }}
>
  <span class="caret" aria-hidden="true"></span>
  {#if thanked}
    <div class="ask-head">
      <span class="ask-heart full"><Icon name="heart" size={15} /></span>
      <strong id="support-ask-title">Thank you.</strong>
    </div>
    <p class="ask-line">Ko-fi is open in a new tab.</p>
  {:else}
    <div class="ask-head">
      <span class="ask-heart"><Icon name="heart" size={15} /></span>
      <strong id="support-ask-title">Has Azimut helped you?</strong>
    </div>
    <p class="ask-line">It's made by one analyst, in their spare time.</p>
    <div class="ask-actions">
      <a class="btn btn-primary ask-support" href={kofi} target="_blank" rel="noreferrer" onclick={onsupport}>
        <Icon name="heart" size={13} /> Support
      </a>
      <button type="button" class="btn ask-later" onclick={onlater}>Later</button>
    </div>
  {/if}
</div>

<style>
  .support-ask {
    position: absolute;
    top: calc(100% + 11px);
    right: -12px;
    z-index: 2;
    width: 292px;
    padding: 14px 14px 13px;
    border: 1px solid var(--border-strong);
    border-radius: var(--r-lg);
    background: var(--bg-2);
    box-shadow: var(--shadow-2);
    color: var(--text-1);
    font-size: var(--fs-sm);
    text-align: left;
    white-space: normal;
    /* grows out of the heart on Tip, and shrinks back into it */
    transform-origin: calc(100% - 34px) -10px;
  }
  .support-ask:not(.armed) {
    pointer-events: none;
  }
  /* A dialog or the media viewer opened while the card is up lies under the top bar:
     the card steps aside. */
  :global(:root:has([aria-modal='true'], [role='alertdialog'], [data-guide='media.viewer'])) .support-ask {
    visibility: hidden;
  }
  .caret {
    position: absolute;
    top: -6px;
    right: 28px;
    width: 11px;
    height: 11px;
    border-top: 1px solid var(--border-strong);
    border-left: 1px solid var(--border-strong);
    background: var(--bg-2);
    transform: rotate(45deg);
  }
  .ask-head {
    display: flex;
    align-items: center;
    gap: 10px;
  }
  .ask-head strong {
    font-size: var(--fs-md);
    font-weight: 600;
  }
  .ask-heart {
    display: grid;
    flex: none;
    place-items: center;
    width: 28px;
    height: 28px;
    border-radius: 50%;
    background: var(--accent-soft);
    color: var(--accent);
  }
  .ask-heart.full :global(svg) {
    fill: var(--accent);
  }
  .ask-line {
    margin: 7px 0 0 38px;
    color: var(--text-2);
    line-height: 1.45;
  }
  .ask-actions {
    display: flex;
    gap: 8px;
    margin: 13px 0 0 38px;
  }
  .ask-support {
    display: inline-flex;
    flex: 1;
    align-items: center;
    justify-content: center;
    gap: 7px;
    text-decoration: none;
  }
  .ask-support :global(svg) {
    fill: currentColor;
  }
  .ask-later {
    border: 1px solid var(--border-strong);
    background: transparent;
    color: var(--text-2);
  }
  .ask-later:hover {
    background: var(--bg-3);
    color: var(--text-1);
  }
</style>
