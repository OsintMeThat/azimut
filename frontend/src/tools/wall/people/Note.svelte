<script>
  /**
   * A note or a theory: words that are only this wall's, never a fact of the case. A theory
   * counts what speaks for it and against it (`weighed`), drawn from a card to it, and says
   * where it stands. One with nothing against it says so: that is a search still to be made.
   */
  import { untrack } from 'svelte';
  import Icon from '../../../components/Icon.svelte';

  let {
    free,
    /** `{ pro, con }` for a theory. */
    weight = { pro: 0, con: 0 },
    editing = false,
    /** Called with the words once they are done with. */
    ondone,
    /** Called with the press that asks to change where a theory stands. */
    onstate = null,
  } = $props();

  let text = $state('');
  let area = $state();
  $effect(() => {
    if (!editing) return;
    untrack(() => (text = free.text));
    area?.focus();
    area?.select();
  });
  let given = false;
  function done(keep = true) {
    if (given) return;
    given = true;
    queueMicrotask(() => (given = false));
    ondone(keep ? text.trim() : null);
  }
  const KINDS = { open: 'Theory', leading: 'Theory, the likeliest so far', dropped: 'Theory, dropped' };
  const standing = $derived(free.state in KINDS ? free.state : 'open');
  const all = $derived(Math.max(1, weight.pro + weight.con));
</script>

<div class="{free.kind} {free.kind === 'theory' ? standing : ''}">
  {#if free.kind === 'theory'}
    <button type="button" class="kind" tabindex="-1" title="Say where it stands" onpointerdown={(event) => event.stopPropagation()} ondblclick={(event) => event.stopPropagation()} onclick={onstate}>
      {#if standing === 'leading'}<Icon name="star" size={11} />{/if}{KINDS[standing]}<Icon name="chevronDown" size={11} />
    </button>
  {/if}
  {#if editing}
    <!-- the words of the card itself: a press in them is not a press on the card -->
    <textarea bind:this={area} bind:value={text} maxlength="2000" spellcheck="true" dir="auto"
      aria-label={free.kind === 'theory' ? 'The theory' : 'The note'} placeholder={free.kind === 'theory' ? 'What may have happened' : 'A question, a doubt, a reminder'}
      onpointerdown={(event) => event.stopPropagation()} ondblclick={(event) => event.stopPropagation()} onblur={() => done()}
      onkeydown={(event) => {
        event.stopPropagation();
        if (event.key === 'Escape') done(false);
        if (event.key === 'Enter' && !event.shiftKey) { event.preventDefault(); done(); }
      }}></textarea>
  {:else}
    <p dir="auto" class:blank={!free.text}>{free.text || (free.kind === 'theory' ? 'What may have happened' : 'Write something')}</p>
  {/if}
  {#if free.kind === 'theory'}
    {#if !weight.pro && !weight.con}
      <small>Pull a card's dot onto it: for, or against.</small>
    {:else}
      <div class="scales" title="{weight.pro} for, {weight.con} against, on this wall">
        <span class="pro"><i style:width="{(weight.pro / all) * 100}%"></i></span><b>{weight.pro}</b><em>for</em>
        {#if weight.con}
          <span class="con"><i style:width="{(weight.con / all) * 100}%"></i></span><b>{weight.con}</b><em>against</em>
        {:else}
          <small class="wide">Nothing against yet. Worth looking for.</small>
        {/if}
      </div>
    {/if}
  {/if}
</div>

<style>
  .note,
  .theory {
    display: flex;
    flex-direction: column;
    width: 100%;
    height: 100%;
    border-radius: inherit;
  }
  .note {
    padding: 13px 14px 15px;
    background: linear-gradient(168deg, #e9dfc4, #ddd1b1);
    color: #2b2618;
  }
  .theory {
    gap: 5px;
    padding: 10px 13px 11px;
    background: color-mix(in srgb, var(--accent) 7%, var(--bg-1));
    color: var(--text-1);
  }
  .kind {
    display: inline-flex;
    flex: none;
    align-items: center;
    align-self: flex-start;
    gap: 3px;
    margin: -2px -5px;
    padding: 2px 5px;
    border-radius: var(--r-sm);
    color: var(--accent);
    font-size: calc(10.5px * min(var(--fine, 1), 1.3));
    font-weight: 650;
    cursor: pointer;
  }
  .kind:hover {
    background: color-mix(in srgb, var(--accent) 14%, transparent);
  }
  .dropped {
    background: var(--bg-1);
  }
  .dropped .kind {
    color: var(--text-3);
  }
  .dropped p {
    color: var(--text-3);
    text-decoration: line-through;
  }
  small {
    color: var(--text-3);
    font-size: calc(10.5px * min(var(--fine, 1), 1.15));
    line-height: 1.35;
  }
  .wide {
    grid-column: 1 / -1;
  }
  p,
  textarea {
    flex: 1;
    min-height: 0;
    margin: 0;
    overflow: hidden;
    font: inherit;
    font-size: 12.5px;
    line-height: 18px;
    white-space: pre-wrap;
    overflow-wrap: anywhere;
  }
  .theory p,
  .theory textarea {
    font-size: calc(13.5px * min(var(--fine, 1), 1.15));
    font-weight: 600;
    line-height: calc(18.5px * min(var(--fine, 1), 1.15));
  }
  textarea {
    width: 100%;
    padding: 0;
    overflow-y: auto;
    border: 0;
    outline: none;
    resize: none;
    background: transparent;
    color: inherit;
    user-select: text;
    cursor: text;
  }
  textarea::placeholder,
  .blank {
    color: inherit;
    opacity: 0.5;
  }
  .scales {
    display: grid;
    grid-template-columns: 1fr auto auto;
    align-items: center;
    gap: 3px 5px;
    color: var(--text-3);
    font-size: 10.5px;
  }
  .scales b {
    color: var(--text-1);
    font-variant-numeric: tabular-nums;
    text-align: right;
  }
  .scales em {
    width: 40px;
    font-style: normal;
  }
  .pro,
  .con {
    height: 4px;
    overflow: hidden;
    border-radius: 3px;
    background: var(--bg-3);
  }
  .scales i {
    display: block;
    height: 100%;
    border-radius: 3px;
    background: var(--ok);
    transition: width var(--motion-pop, 0.2s) var(--ease-out, ease-out);
  }
  .con i {
    background: var(--danger);
  }
</style>
