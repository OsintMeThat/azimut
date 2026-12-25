<script>
  /**
   * Somebody of the family on the day read: their face, their name, their years, where they lived.
   * Over, beside and under the card, a parent, a partner or a child is added in one press.
   */
  import Icon from '../../../components/Icon.svelte';
  import { many } from '../../../lib/wall/cardFacts.js';
  import Face from '../Face.svelte';
  import CardActs from '../orbat/CardActs.svelte';

  let {
    entity,
    name,
    years = '',
    home = '',
    /** Dead by the day read. */
    late = false,
    picked = false,
    active = false,
    /** What is argued about whose child they are, in words. */
    doubt = '',
    /** Both parents are known: no third is asked for. */
    full = false,
    show = { years: true, homes: false },
    /** Whether anybody drawn or folded is their child, and what a fold hides (`planFamily`'s `inside`). */
    holds = false,
    folded = false,
    inside = null,
    waiting = [],
    faded = false,
    aimed = false,
    oncard,
    onpress = null,
    onmenu,
    /** `onadd('parent' | 'partner' | 'child')` */
    onadd,
    onfold,
    onwaiting,
  } = $props();

  const REL = { over: 'parent', beside: 'partner', under: 'child' };
  const adds = $derived([!full && { where: 'over', label: 'Parent', title: 'Add a parent' }, { where: 'beside', label: 'Partner', title: 'Add a partner' }, { where: 'under', label: 'Child', title: 'Add a child' }].filter(Boolean));
  const people = $derived(many(inside?.units ?? 0, 'person', 'people'));
  const branch = $derived(holds ? {
    folded, count: inside?.units ?? 0, news: inside?.news, disputed: inside?.disputed,
    title: folded ? `Show the ${people} after them${inside?.news ? ', something new' : ''}${inside?.disputed ? ', something disputed' : ''}` : 'Fold their children and all after',
  } : null);
  const aloud = $derived([name, years, late && !/ to |Died/.test(years) && 'dead by that day', home && `lives in ${home}`, doubt, entity.status === 'suggested' && 'only proposed', folded && inside && `${people} folded`].filter(Boolean).join(', '));
</script>

<div class="kin" class:late class:picked class:faded class:aimed class:offered={entity.status === 'suggested'}>
  <button type="button" class="card" data-card tabindex={active ? 0 : -1} aria-label={aloud} aria-pressed={picked} title={doubt || null} onclick={oncard} onpointerdown={onpress} oncontextmenu={onmenu}>
    <span class="face"><Face {entity} fill /></span>
    <span class="words" class:tight={show.homes && home}>
      <b dir="auto">{name}</b>
      {#if show.years && years}<span class="line">{years}</span>{/if}
      {#if show.homes && home}<span class="line home"><Icon name="pin" size={11} /><span dir="auto">{home}</span></span>{/if}
    </span>
  </button>
  {#if doubt}<span class="mark" title={doubt}>!</span>{/if}
  <CardActs {name} {active} {picked} {adds} {branch} {waiting} onadd={(where) => onadd(REL[where])} onedit={oncard} {onmenu} {onfold} {onwaiting} />
</div>

<style>
  .kin { position: relative; width: 100%; height: 100%; }
  .card {
    position: absolute;
    inset: 0;
    display: flex;
    align-items: center;
    width: 100%;
    padding: 0;
    overflow: hidden;
    border: 1px solid var(--border-strong);
    border-radius: var(--r-lg);
    background: var(--bg-2);
    box-shadow: var(--shadow-1);
    color: var(--text-1);
    text-align: start;
    cursor: pointer;
    transition: border-color var(--motion-hover) var(--ease);
  }
  .card:hover { border-color: color-mix(in srgb, var(--graph-actor) 70%, transparent); }
  .card:focus-visible,
  .picked > .card { outline: 2px solid var(--accent); outline-offset: 2px; }
  .aimed > .card { outline: 3px solid var(--accent); outline-offset: 3px; }
  .faded > .card { opacity: 0.35; }
  .offered > .card { border-style: dashed; }
  .face { flex: none; align-self: stretch; width: 64px; }
  .late .face { filter: grayscale(1); opacity: 0.72; }
  .words { display: grid; flex: 1; min-width: 0; gap: 2px; padding: 6px 10px; }
  b {
    display: -webkit-box;
    overflow: hidden;
    -webkit-box-orient: vertical;
    -webkit-line-clamp: 2;
    line-clamp: 2;
    font-size: 14px;
    font-weight: 600;
    line-height: 1.18;
    overflow-wrap: anywhere;
    /* room for the tails of a "y", which the clamp would cut */
    padding-bottom: 0.18em;
    margin-bottom: -0.18em;
  }
  .tight b { -webkit-line-clamp: 1; line-clamp: 1; }
  .late b { color: var(--text-2); }
  .line { display: flex; align-items: center; gap: 4px; min-width: 0; color: var(--text-2); font-size: 12px; line-height: 1.3; white-space: nowrap; }
  .line > span { overflow: hidden; text-overflow: ellipsis; }
  .home :global(svg) { flex: none; color: var(--graph-place); }
  .mark {
    position: absolute;
    top: -7px;
    left: -7px;
    display: grid;
    place-items: center;
    width: 17px;
    height: 17px;
    border-radius: 50%;
    background: var(--warn);
    color: var(--bg-0);
    font-size: 12px;
    font-weight: 800;
    line-height: 1;
  }
  :global(.far) .line { display: none; }
  :global(.far) b { font-size: 19px; line-height: 1.08; }
</style>
