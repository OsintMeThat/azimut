<script>
  /**
   * The one hint that would tell more, under the clue list once a result is in (`lib/landmarks/coach.js`):
   * a clue found nowhere first, then the clue found almost everywhere and what would
   * say more of it. Each clue's own share sits on its row in the list. Held back while the clues have
   * changed since they were scored.
   */
  import Icon from '../../components/Icon.svelte';
  import { coachHint } from '../../lib/landmarks/coach.js';

  let {
    /** The score's answer, or null: its `worth` (else its `weak`) is read. */
    result = null,
    /** The clues as the routes take them (Clue JSON), in the list's order. */
    clues = [],
    /** The result was scored on clues changed since. */
    stale = false,
    /** The clues are a pattern's things, listed rather than drawn. */
    pattern = false,
    /** Whether the lens and the eye's height are said: a line's loose bends are then not the camera's. */
    cameraKnown = true,
    /** Whether the hint shows here: Results says it beside the count while the top tier is too wide. */
    hint: showHint = true,
  } = $props();

  const hint = $derived(result && !stale && showHint ? coachHint(result, clues, { pattern, cameraKnown }) : null);
</script>

{#if result && !stale}
  <p class="lc-key">Rare clues narrow it most.</p>
{/if}
{#if hint}
  <div class="lc-hint" role="note">
    <Icon name="bulb" size={13} />
    <p>
      {#if hint.says}<span class="lc-says">{hint.says}</span>{/if}
      <strong>{hint.text}</strong>
    </p>
  </div>
{/if}

<style>
  .lc-key {
    margin: 0;
    color: var(--text-3);
    font-size: 11px;
    line-height: 1.4;
  }
  .lc-hint {
    display: grid;
    grid-template-columns: 13px minmax(0, 1fr);
    gap: 7px;
    align-items: start;
    padding: 7px 9px;
    border-radius: var(--r-md);
    background: color-mix(in srgb, var(--text-1) 4%, transparent);
    color: var(--text-2);
  }
  .lc-hint :global(svg) {
    margin-top: 1px;
    color: var(--warn);
  }
  .lc-hint p {
    display: grid;
    gap: 2px;
    margin: 0;
    font-size: var(--fs-xs);
    line-height: 1.45;
  }
  .lc-says {
    color: var(--text-2);
  }
  .lc-hint strong {
    color: var(--text-1);
    font-weight: 500;
  }
</style>
