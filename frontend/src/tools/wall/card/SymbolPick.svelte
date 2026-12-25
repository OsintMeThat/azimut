<script>
  /** What a unit does and how big it is, picked on the symbols themselves. */
  import FloatingMenu from '../../../components/FloatingMenu.svelte';
  import Icon from '../../../components/Icon.svelte';
  import { toast } from '../../../lib/state.svelte.js';
  import { ECHELONS, readArm, readEchelon } from '../../../lib/wall/echelon.js';
  import { holdsKeys } from '../../../lib/wall/keys.js';
  import { ARMS, unitKind } from '../../../lib/wall/symbols.js';
  import UnitSymbol from '../UnitSymbol.svelte';

  let { wall, entity, side = 'unknown', anchor, onclose } = $props();

  const arm = $derived(entity.attrs?.arm ?? null);
  const size = $derived(readEchelon(entity.attrs?.echelon));
  // "41st Mechanized Brigade" says both: offered, never filled by itself
  const said = $derived({ arm: readArm(entity.label), echelon: readEchelon(entity.label) });
  const offer = $derived((said.arm && !arm) || (said.echelon && !size) ? { arm: arm ?? said.arm, echelon: size ?? said.echelon } : null);

  const put = (attrs) => wall.patchEntity(entity.id, { attrs }).catch((e) => toast(e.message, 'danger'));
</script>

<FloatingMenu {anchor} width={316} role="dialog" label="Symbol" {onclose}>
  <div class="symbols" use:holdsKeys>
    {#if offer}
      <button type="button" class="fm-item said" onclick={() => put({ arm: offer.arm, echelon: offer.echelon })}>
        <UnitSymbol {side} arm={offer.arm} echelon={offer.echelon} size={30} /><span class="fm-grow">{unitKind(offer.arm, offer.echelon)}, as its name says</span>
      </button>
    {/if}
    <div class="fm-head">What it does</div>
    <div class="arms" role="group" aria-label="What it does">
      {#each ARMS as one (one.key)}
        <button type="button" class:on={arm === one.key} aria-pressed={arm === one.key} title={arm === one.key ? 'Press again to take it off' : one.label} onclick={() => put({ arm: arm === one.key ? null : one.key })}>
          <UnitSymbol {side} arm={one.key} size={38} /><span>{one.label}</span>
        </button>
      {/each}
    </div>
    <div class="fm-head">How big it is</div>
    <div class="sizes" role="group" aria-label="How big it is">
      {#each ECHELONS as one (one.key)}
        <button type="button" class:on={size === one.key} aria-pressed={size === one.key} onclick={() => put({ echelon: size === one.key ? null : one.key })}>{one.label}</button>
      {/each}
    </div>
    {#if arm || entity.attrs?.echelon}
      <button type="button" class="fm-item" onclick={() => put({ arm: null, echelon: null })}><Icon name="x" size={14} /><span class="fm-grow">Not a unit</span></button>
    {/if}
  </div>
</FloatingMenu>

<style>
  .symbols { display: grid; gap: 4px; padding: 2px; }
  .said { border: 1px solid var(--border); }
  .arms { display: grid; grid-template-columns: repeat(4, 1fr); gap: 4px; }
  .arms button { display: grid; justify-items: center; align-content: start; gap: 2px; padding: 5px 2px; border: 1px solid transparent; border-radius: var(--r-sm); color: var(--text-2); font-size: 10px; line-height: 1.2; text-align: center; cursor: pointer; }
  .arms button:hover, .sizes button:hover { background: var(--bg-3); color: var(--text-1); }
  .arms button.on, .sizes button.on { border-color: var(--accent); background: var(--accent-soft); color: var(--text-1); }
  .sizes { display: flex; flex-wrap: wrap; gap: 4px; padding: 0 4px 4px; }
  .sizes button { padding: 3px 8px; border: 1px solid var(--border); border-radius: var(--r-sm); color: var(--text-2); font-size: var(--fs-xs); cursor: pointer; }
</style>
