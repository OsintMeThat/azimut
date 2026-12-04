<script>
  /**
   * What each clue tells, as it is drawn: a row per clue with a small gauge of the share of the views it
   * is found in, and under them the one hint that would tell more (`lib/landmarks/coach.js`). A clue
   * found almost everywhere is grey, one found nowhere is said so; a press on a row picks the clue.
   * Shown once a result is in; faded while the clues have changed since it was scored.
   */
  import Icon from '../../components/Icon.svelte';
  import KindGlyph from './KindGlyph.svelte';
  import { kindColour } from '../../lib/landmarks/laid.js';
  import { coachHint, worthRows } from '../../lib/landmarks/coach.js';

  let {
    /** The score's answer, or null: its `worth` (else its `weak`) is read. */
    result = null,
    /** The clues as the routes take them (Clue JSON), in the list's order. */
    clues = [],
    /** The result was scored on clues changed since. */
    stale = false,
    /** The clue picked, by id. */
    focus = null,
    /** A clue picked from a row, by id. */
    onfocus = () => {},
  } = $props();

  const rows = $derived(result ? worthRows(result, clues) : []);
  const known = $derived(rows.some((row) => row.share !== null));
  const hint = $derived(result && !stale ? coachHint(result, clues) : null);

  /** A row's hover line: the engine's words, else the share in words. */
  const titleOf = (row) => row.says || (row.share === null ? 'Not scored yet' : `Found in ${row.text} of the views here`);
</script>

{#if known}
  <section class="lc" class:stale aria-label="What each clue tells">
    <h4 class="lc-head">What each clue tells</h4>
    <ul class="lc-rows">
      {#each rows as row (row.id)}
        <li>
          <button
            type="button"
            class="lc-row {row.tone ?? 'unsaid'}"
            class:on={row.id === focus}
            class:hinted={hint?.id === row.id}
            aria-pressed={row.id === focus}
            title={titleOf(row)}
            onclick={() => onfocus(row.id)}
          >
            <span class="lc-n">{row.n}</span>
            <span class="lc-glyph" style:color={kindColour(row.kind)}><KindGlyph kind={row.kind} size={13} /></span>
            <span class="lc-name">{row.label}</span>
            <span class="lc-gauge" aria-hidden="true"><i style:width="{Math.round((row.share ?? 0) * 100)}%"></i></span>
            <span class="lc-share">{row.share === null ? '–' : row.text}</span>
          </button>
        </li>
      {/each}
    </ul>
    <p class="lc-key">The fewer views a clue is found in, the more it tells.</p>
    {#if hint}
      <div class="lc-hint" role="note">
        <Icon name="bulb" size={13} />
        <p>
          {#if hint.says}<span class="lc-says">{hint.says}</span>{/if}
          <strong>{hint.text}</strong>
        </p>
      </div>
    {/if}
  </section>
{/if}

<style>
  .lc {
    display: grid;
    gap: 6px;
    transition: opacity var(--motion-hover, 120ms) ease;
  }
  .lc.stale {
    opacity: 0.55;
  }
  .lc-head {
    margin: 0;
    color: var(--text-3);
    font-size: 10.5px;
    font-weight: 600;
    letter-spacing: 0.06em;
    text-transform: uppercase;
  }
  .lc-rows {
    display: grid;
    gap: 1px;
    margin: 0;
    padding: 0;
    list-style: none;
  }
  .lc-row {
    display: grid;
    grid-template-columns: 14px 14px minmax(0, 1fr) 64px 50px;
    align-items: center;
    gap: 7px;
    width: 100%;
    padding: 3px 6px;
    border: none;
    border-radius: var(--r-sm);
    background: transparent;
    color: var(--text-2);
    font: inherit;
    font-size: var(--fs-xs);
    text-align: left;
    cursor: pointer;
  }
  .lc-row:hover {
    background: color-mix(in srgb, var(--text-1) 6%, transparent);
    color: var(--text-1);
  }
  .lc-row.on {
    background: color-mix(in srgb, var(--text-1) 8%, transparent);
    box-shadow: inset 2px 0 0 var(--accent);
    color: var(--text-1);
  }
  .lc-row:focus-visible {
    outline: none;
    box-shadow: inset 0 0 0 2px var(--accent);
  }
  .lc-n {
    color: var(--text-3);
    font-size: 11px;
    font-variant-numeric: tabular-nums;
    text-align: right;
  }
  .lc-glyph {
    display: grid;
    place-items: center;
  }
  .lc-name {
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  .lc-gauge {
    position: relative;
    height: 5px;
    border-radius: 3px;
    background: color-mix(in srgb, var(--text-1) 8%, transparent);
    overflow: hidden;
  }
  .lc-gauge i {
    position: absolute;
    inset: 0 auto 0 0;
    border-radius: 3px;
    background: var(--ok);
  }
  .lc-row.little .lc-gauge i {
    background: var(--text-3);
  }
  .lc-row.nowhere .lc-gauge {
    box-shadow: inset 0 0 0 1px color-mix(in srgb, var(--warn) 70%, transparent);
  }
  .lc-share {
    color: var(--text-3);
    font-size: 11px;
    font-variant-numeric: tabular-nums;
    text-align: right;
    white-space: nowrap;
  }
  .lc-row.little .lc-share {
    color: var(--text-2);
  }
  .lc-row.nowhere .lc-share {
    color: var(--warn);
  }
  .lc-row.hinted .lc-name {
    color: var(--text-1);
  }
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
    padding: 6px 8px;
    border-radius: var(--r-md);
    background: color-mix(in srgb, var(--text-1) 4%, transparent);
    color: var(--text-2);
  }
  .lc-hint :global(svg) {
    margin-top: 1px;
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
