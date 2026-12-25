<script>
  /** Where a new one goes: the card it is about, by name, and how to change it. */
  import Icon from '../../../components/Icon.svelte';
  import Face from '../Face.svelte';
  import UnitSymbol from '../UnitSymbol.svelte';

  let { how, entity, name, side = 'unknown', /** Taken off, it goes nowhere in particular. */ onclear = null } = $props();
</script>

<div class="where">
  <span>{how}</span>
  <span class="target">
    {#if entity?.attrs?.arm || entity?.attrs?.echelon}<UnitSymbol side={side ?? 'unknown'} arm={entity.attrs.arm ?? null} echelon={entity.attrs.echelon ?? null} size={24} />{:else}<Face {entity} size={22} />{/if}
    <b dir="auto">{name}</b>
    {#if onclear}<button type="button" title="Take it out of there" aria-label="Not {how.toLowerCase()} {name}" onclick={onclear}><Icon name="x" size={12} /></button>{/if}
  </span>
</div>

<style>
  .where { display: flex; align-items: center; gap: 8px; color: var(--text-2); font-size: var(--fs-sm); }
  .where > span:first-child { flex: none; }
  .target { display: flex; align-items: center; gap: 7px; min-width: 0; height: 32px; padding: 0 4px 0 6px; border: 1px solid var(--border-strong); border-radius: var(--r-sm); background: var(--bg-2); color: var(--text-1); }
  b { overflow: hidden; padding-inline-end: 4px; font-weight: 600; text-overflow: ellipsis; white-space: nowrap; }
  button { display: grid; flex: none; place-items: center; width: 22px; height: 22px; border-radius: var(--r-sm); color: var(--text-3); cursor: pointer; }
  button:hover { background: var(--bg-3); color: var(--text-1); }
</style>
