<script>
  /**
   * A pasted list as it was read, before anything is filed: each line under the one it goes under,
   * with the sign of its size and kind, and which of them the case already holds. An organization
   * whose name says neither may be a company: it takes no military sign.
   */
  import Icon from '../../../components/Icon.svelte';
  import { typeIcon } from '../../../lib/entityTypes.svelte.js';
  import { unitKind } from '../../../lib/wall/symbols.js';
  import UnitSymbol from '../UnitSymbol.svelte';

  let {
    /** `linesIn`'s: `[{ label, type, attrs, under }]`. */
    lines,
    /** What the case holds of each (`heldLines`), or null. */
    held = [],
    side = null,
  } = $props();

  const depths = $derived.by(() => {
    const out = [];
    for (const { under } of lines) out.push(under === null ? 0 : out[under] + 1);
    return out;
  });
</script>

<ul class="lines" aria-label="As it is read">
  {#each lines as { label, type, attrs }, i (i)}
    <li style:--deep={Math.min(depths[i], 8)} aria-level={depths[i] + 1} title={type === 'organization' ? unitKind(attrs?.arm, attrs?.echelon) || 'No size or kind read off its name' : undefined}>
      {#if attrs?.arm || attrs?.echelon}<UnitSymbol side={side ?? 'unknown'} arm={attrs.arm ?? null} echelon={attrs.echelon ?? null} size={22} />{:else}<span class="kind"><Icon name={typeIcon(type)} size={13} /></span>{/if}
      <span class="name" dir="auto">{label}</span>
      {#if held[i]}<small>in the case</small>{/if}
    </li>
  {/each}
</ul>

<style>
  .lines {
    flex: 1 1 auto;
    min-height: 60px;
    max-height: 300px;
    margin: 0;
    padding: 4px 6px;
    overflow: auto;
    border: 1px solid var(--border);
    border-radius: var(--r-md);
    background: var(--bg-0);
    list-style: none;
  }
  li {
    display: flex;
    align-items: center;
    gap: 7px;
    min-height: 26px;
    padding-inline-start: calc(var(--deep) * 16px);
    /* a rule down each step, so that a long list still says what stands under what */
    background: repeating-linear-gradient(90deg, transparent 0 11px, var(--border-strong) 11px 12px, transparent 12px 16px) 0 0 / calc(var(--deep) * 16px) 100% no-repeat;
    font-size: var(--fs-sm);
  }
  .kind { display: grid; flex: none; place-items: center; width: 22px; color: var(--text-2); }
  .name { min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  small { flex: none; margin-inline-start: auto; color: var(--text-2); font-size: var(--fs-xs); }
</style>
