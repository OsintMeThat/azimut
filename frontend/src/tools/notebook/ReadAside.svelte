<script>
  /**
   * Beside a note read: where it stands in its library (its shelf, which of how many, the
   * note before and after it in the reading order), its contents with the heading being
   * read marked, and the notes that cite it. Every line is one press away.
   */
  import Icon from '../../components/Icon.svelte';

  let {
    shelf = null, position = 0, of = 0, previous = null, next = null, headings = [], activeLine = -1, cited = [], titles,
    onopen = () => {}, onjump = () => {},
  } = $props();

  let allCites = $state(false);
  const shown = $derived(allCites ? cited : cited.slice(0, 10));
  // the levels the contents list: a note headed by one title lists the ones under it
  const top = $derived(headings.length > 1 && headings.filter((one) => one.level === 1).length === 1 && headings[0].level === 1
    ? headings.slice(1) : headings);
</script>

<aside class="read-aside" aria-label="About this note">
  {#if shelf}
    <section class="where" style:--c={shelf.colour}>
      <p class="spot"><i class="dot" aria-hidden="true"></i><b>{shelf.name}</b><span>{position} of {of}</span></p>
      <div class="steps">
        <button type="button" class="step" disabled={!previous} title={previous ? titles.get(previous.id) : 'The first note'}
          onclick={() => previous && onopen(previous.id, previous.shelf.id)}><Icon name="chevronLeft" size={14} /> Previous</button>
        <button type="button" class="step" disabled={!next} title={next ? titles.get(next.id) : 'The last note'}
          onclick={() => next && onopen(next.id, next.shelf.id)}>Next <Icon name="chevronRight" size={14} /></button>
      </div>
    </section>
  {/if}

  <section>
    <h4>On this page</h4>
    {#if top.length}
      <ol class="contents">
        {#each top as heading (heading.line)}
          <li class:sub={heading.level === 3 || (heading.level === 2 && top.some((one) => one.level === 1))}>
            <button type="button" class:on={heading.line === activeLine} title={heading.text} onclick={() => onjump(heading.line)}>{heading.text}</button>
          </li>
        {/each}
      </ol>
    {:else}
      <p class="none">No headings.</p>
    {/if}
  </section>

  <section>
    <h4>Cited by <span class="count">{cited.length}</span></h4>
    {#if cited.length}
      <ul class="cites">
        {#each shown as id (id)}
          <li><button type="button" title={titles.get(id)} onclick={() => onopen(id, null)}>{titles.get(id) ?? 'Note'}</button></li>
        {/each}
      </ul>
      {#if cited.length > shown.length}
        <button type="button" class="more" onclick={() => (allCites = true)}>Show all {cited.length}</button>
      {/if}
    {:else}
      <p class="none">No note cites this one.</p>
    {/if}
  </section>
</aside>

<style>
  .read-aside {
    flex: 0 0 248px; min-width: 0; overflow: auto; padding: 16px 12px 28px; border-left: 1px solid var(--border);
    background: var(--bg-1); display: flex; flex-direction: column; gap: 22px;
  }
  h4 {
    display: flex; align-items: center; gap: 6px; margin: 0 0 8px 4px; color: var(--text-3); font-size: 10.5px; font-weight: 650;
    letter-spacing: .08em; text-transform: uppercase;
  }
  .where { padding: 10px; border: 1px solid var(--border); border-radius: var(--r-lg); display: flex; flex-direction: column; gap: 8px; }
  .spot { display: flex; align-items: center; gap: 7px; margin: 0; color: var(--text-2); font-size: var(--fs-xs); min-width: 0; }
  .spot b { color: var(--text-1); font-weight: 600; min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .spot span { margin-left: auto; white-space: nowrap; font-variant-numeric: tabular-nums; }
  .dot { flex: none; width: 7px; height: 7px; border-radius: 50%; background: var(--c); }
  .steps { display: flex; gap: 6px; }
  .step {
    flex: 1; display: inline-flex; align-items: center; justify-content: center; gap: 3px; height: 26px; border: 1px solid var(--border);
    border-radius: var(--r-md); background: var(--bg-2); color: var(--text-1); font: inherit; font-size: var(--fs-xs); cursor: pointer;
  }
  .step:hover:not(:disabled) { background: var(--bg-3); }
  .step:disabled { opacity: .45; cursor: default; }
  .contents { list-style: none; margin: 0; padding: 0; border-left: 1px solid var(--border); }
  .contents button, .cites button {
    display: block; width: 100%; padding: 4px 8px 4px 11px; margin-left: -1px; border: none; border-left: 2px solid transparent;
    background: none; color: var(--text-2); font: inherit; font-size: var(--fs-xs); line-height: 1.35; text-align: left; cursor: pointer;
  }
  .contents .sub button { padding-left: 22px; }
  .contents button:hover, .cites button:hover { color: var(--text-1); }
  .contents button.on { color: var(--accent); border-left-color: var(--accent); }
  .cites { list-style: none; margin: 0; padding: 0; }
  .cites button { margin: 0; border-left: none; border-radius: var(--r-md); color: var(--text-1); }
  .cites button:hover { background: var(--bg-2); }
  .count { color: var(--text-3); font-variant-numeric: tabular-nums; }
  .none { margin: 0 4px; color: var(--text-3); font-size: var(--fs-xs); }
  .more { margin: 4px; border: none; background: none; color: var(--text-2); font: inherit; font-size: var(--fs-xs); text-decoration: underline; cursor: pointer; }
  button:focus-visible { outline: 2px solid var(--accent); outline-offset: -2px; }
</style>
