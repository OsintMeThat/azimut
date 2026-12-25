<script>
  /**
   * Beside the case's name: how the case stands with its saves online, and the way to them. Flat
   * like the bar it sits in, with a tray and a slip of its own: the slip waits over the tray while
   * something is to go, and lies in it once everything is saved. Its words are `buttonWords`
   * (`lib/saveWords.js`), its state `lib/saves.svelte.js`, and what opens under it `SavePanel`.
   *
   * A scratch session has no saves, so nothing shows: *Keep as case…* stands there instead.
   */
  import { untrack } from 'svelte';
  import { closeOnOutsidePointer } from '../../lib/dismiss.js';
  import { isTopOverlay, joinOverlays } from '../../lib/overlayStack.js';
  import { saves, showSavesOf, watchSaves } from '../../lib/saves.svelte.js';
  import { buttonWords } from '../../lib/saveWords.js';
  import { caseState } from '../../lib/state.svelte.js';
  import SavePanel from './SavePanel.svelte';

  const PANEL = 392;

  const words = $derived(saves.caseId ? buttonWords(saves.state, { run: saves.run }) : null);
  // what could not be read has no words of its own, and the panel says why
  const shown = $derived(words ?? (saves.failed ? { face: 'idle', before: '', lead: '', text: 'Saves', title: 'See what is wrong', share: null } : null));

  let root = $state(null);
  let button = $state(null);
  /** How far left of the button the panel hangs, for a window it would leave on the right. */
  let back = $state(0);

  $effect(() => {
    const current = caseState.current;
    const id = current && !current.scratch ? current.id : null;
    untrack(() => showSavesOf(id));
  });
  $effect(() => watchSaves());

  // The panel is one of the overlays: Escape and the browser's Back close it, once whatever it
  // opened over itself (a folder being picked, a question) is gone.
  const self = {};
  function close({ focus = true } = {}) {
    saves.panelOpen = false;
    if (focus) button?.focus();
  }
  $effect(() => {
    if (!saves.panelOpen || !root) return;
    const left = root.getBoundingClientRect().left;
    back = Math.max(0, Math.min(left - 8, left + PANEL + 12 - window.innerWidth));
    const leave = joinOverlays(self, close);
    const stop = closeOnOutsidePointer(root, () => isTopOverlay(self) && close({ focus: false }));
    return () => {
      leave();
      stop?.();
    };
  });
  function onkeydown(event) {
    if (event.key === 'Escape' && saves.panelOpen && isTopOverlay(self)) close();
  }
</script>

<svelte:window {onkeydown} />

{#if shown}
  <div class="saves" bind:this={root}>
    <button
      class="save {shown.face}"
      class:open={saves.panelOpen}
      class:remind={saves.state?.remind}
      bind:this={button}
      title={shown.title}
      aria-haspopup="dialog"
      aria-expanded={saves.panelOpen}
      data-guide="saves.button"
      onclick={() => (saves.panelOpen ? close() : (saves.panelOpen = true))}
    >
      <svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"
           stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
        <path d="M3.5 12.5v5.3a2 2 0 0 0 2 2h13a2 2 0 0 0 2-2v-5.3" />
        <path class="slip" stroke-width="2.4" d="M7.5 6h9" />
      </svg>
      <span class="words">{shown.before}{#if shown.lead}<b dir="auto">{shown.lead}</b>{/if}{shown.text}</span>
    </button>
    {#if shown.face === 'busy'}
      <span class="line" class:unknown={shown.share === null} role="progressbar" aria-label={shown.text} aria-valuemin="0"
            aria-valuemax="100" aria-valuenow={shown.share === null ? undefined : Math.floor(shown.share * 100)}>
        <i style:transform={shown.share === null ? null : `scaleX(${shown.share})`}></i>
      </span>
    {/if}
    {#if saves.panelOpen}
      <div class="hang" style:left="{-back}px" style:width="{PANEL}px">
        <SavePanel onclose={close} />
      </div>
    {/if}
  </div>
{/if}

<style>
  .saves {
    position: relative;
    display: flex;
    flex: 0 1 auto;
    min-width: 56px;
    height: 100%;
    align-items: center;
    /* nearer the case's name than the bar's own gap: it speaks of that case */
    margin-left: -6px;
  }
  .saves::before {
    content: '';
    flex: none;
    width: 1px;
    height: 14px;
    margin-right: 5px;
    background: var(--border-strong);
  }
  .save {
    display: flex;
    align-items: center;
    gap: 7px;
    min-width: 0;
    height: 30px;
    padding: 0 10px 0 8px;
    border-radius: var(--r-sm);
    color: var(--text-2);
    font-size: var(--fs-sm);
    white-space: nowrap;
    transition: background var(--motion-hover) var(--ease), color var(--motion-hover) var(--ease);
  }
  .save:hover,
  .save.open {
    background: var(--bg-2);
    color: var(--text-1);
  }
  :global(:root[data-theme='light']) .save:hover,
  :global(:root[data-theme='light']) .save.open {
    background: var(--bg-3);
  }
  .save.due,
  .save.theirs {
    color: var(--text-1);
  }
  svg {
    flex: none;
  }
  .words {
    overflow: hidden;
    text-overflow: ellipsis;
    font-variant-numeric: tabular-nums;
  }
  .words b {
    font-weight: 600;
  }
  .theirs .words b {
    color: var(--info);
  }
  /* a while without a save: the count takes the accent, and nothing else says it */
  .remind.due .words b {
    color: var(--accent);
  }
  :global(:root[data-theme='light']) .remind.due .words b {
    color: var(--accent-hover);
  }
  /* in the tray once everything is saved, over it while something waits */
  .slip {
    transform: translateY(9.5px);
    transition: transform var(--motion-turn) var(--ease-out), stroke var(--motion-turn) var(--ease);
  }
  .due .slip,
  .busy .slip {
    transform: none;
    stroke: var(--accent);
  }
  .theirs .slip {
    transform: none;
    stroke: var(--info);
  }
  .line {
    position: absolute;
    left: 6px;
    right: 0;
    bottom: 0;
    height: 2px;
    overflow: hidden;
  }
  .line i {
    display: block;
    width: 100%;
    height: 100%;
    background: var(--accent);
    transform-origin: left;
    transition: transform 240ms linear;
  }
  .line.unknown i {
    width: 34%;
    animation: along 1.5s ease-in-out infinite alternate;
  }
  @keyframes along {
    from { transform: translateX(0); }
    to { transform: translateX(194%); }
  }
  .hang {
    position: absolute;
    top: calc(100% + 3px);
  }
  /* what the panel opens over the page is a dialog under the top bar: the panel steps aside */
  :global(:root:has([aria-modal='true'], [role='alertdialog'])) .hang {
    visibility: hidden;
  }
  @media (prefers-reduced-motion: reduce) {
    .slip {
      transition: none;
    }
    .line.unknown i {
      width: 100%;
      opacity: 0.5;
      animation: none;
    }
  }
</style>
