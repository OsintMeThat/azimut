<script>
  /**
   * The script editor: an Overpass query, written as Overpass Turbo writes it, run on this machine over the
   * loaded area (`lib/landmarks/overpass.js`). It stands over the photo column, the map left in sight for
   * its results.
   *
   * **Guided** builds the query from blocks: what each looks for, its tag clauses (a value, a pattern with
   * `,i`, a number compared), inside the area or around another block's things, then what is shown (one
   * block, several joined, or the first less the others), the query it writes shown under them. **Free** is
   * the query itself, highlighted, with Turbo's shortcuts a press away and its errors said by line and
   * column as it is typed. **Run** draws the results on the map in the query's `{{style:}}` or Turbo's own,
   * with what each statement gave, and copies them as CSV or GeoJSON. **Use as a thing** makes the query a
   * clue or a pattern's thing, read as the kind picked.
   */
  import { onDestroy, untrack } from 'svelte';
  import Icon from '../../components/Icon.svelte';
  import Seg from './Seg.svelte';
  import { GROUND_KINDS } from '../../lib/landmarks/clues.js';
  import { copyText } from '../../lib/clipboard.js';
  import { QUERY_MAX } from '../../lib/landmarks/named.js';
  import { buildQuery, countLine, ELEMENTS, errorText, kindFromElements, newBlock, OPS, overpassApi, runNotes, setName, SHORTCUTS, tokens } from '../../lib/landmarks/overpass.js';

  let {
    /** The search (state.svelte.js): its loaded area, and where the results are drawn. */
    search,
    /** The routes, handed in by tests. */
    api = overpassApi,
    /** How long the typing rests before the query is checked, milliseconds. */
    waitMs = 400,
  } = $props();

  // what the editor was opened on, read once: the script a thing already holds opens in Free
  const opened = untrack(() => search.scripting);
  let mode = $state(opened?.query ? 'free' : 'guided');
  let blocks = $state([newBlock()]);
  /** What the guided editor shows: the block indexes, joined or one less the others. */
  let show = $state({ sets: [], as: 'union' });
  let text = $state(opened?.query ?? '');
  /** The query Free was last seeded with from Guided: one the hand changed since is never written over. */
  let seeded = $state(null);
  const guided = $derived(buildQuery({ blocks, show }));
  const query = $derived(mode === 'guided' ? guided : text);
  let kind = $state(opened?.kind ?? null);

  // -- checked as it is typed --------------------------------------------------------------------

  let checked = $state.raw(null);
  let checking = 0;
  let timer = null;
  $effect(() => {
    const now = query;
    clearTimeout(timer);
    if (!now.trim()) {
      checked = null;
      return;
    }
    timer = setTimeout(async () => {
      const mine = ++checking;
      try {
        const answer = await api.check(now);
        if (mine === checking) checked = answer;
      } catch (failure) {
        if (mine === checking) checked = { ok: false, errors: [{ line: 1, col: 0, message: failure?.message || 'could not be checked' }] };
      }
    }, waitMs);
  });
  /** Closed: a run still going is stopped on the app's side, and its late answer dropped. */
  let closed = false;
  onDestroy(() => {
    closed = true;
    clearTimeout(timer);
    const id = running;
    running = null;
    if (id) void Promise.resolve(api.cancel(id)).catch(() => null);
  });
  const errors = $derived(checked?.errors ?? []);
  const badLines = $derived(new Set(errors.map((one) => one.line)));

  // -- run over the area ---------------------------------------------------------------------------

  let running = $state(null);
  let ran = $state.raw(null);
  let failed = $state('');
  async function run() {
    if (!search.ready || running || !query.trim()) return;
    const id = `run-${Date.now().toString(36)}`;
    running = id;
    failed = '';
    try {
      const answer = await api.run(search.loadedId, query, id);
      if (closed || running !== id) return;
      ran = answer;
      search.setScriptResult(answer?.ok ? answer : null);
      if (!kind && answer?.elements) kind = kindFromElements(answer.elements);
    } catch (failure) {
      if (!closed && running === id) failed = failure?.message || 'The query could not run';
    } finally {
      if (!closed && running === id) running = null;
    }
  }
  async function stop() {
    const id = running;
    running = null;
    if (id) await api.cancel(id).catch(() => null);
  }

  const total = $derived((ran?.counts ?? []).reduce((sum, one) => sum + (Number(one.total) || 0), 0));
  const canUse = $derived(Boolean(search.scripting?.onuse) && Boolean(query.trim()) && query.length <= QUERY_MAX && !errors.length && Boolean(kind));

  function use() {
    if (!canUse) return;
    search.scripting.onuse({ kind, query: query.trim() });
    search.closeScript();
  }

  // -- the guided blocks -----------------------------------------------------------------------------

  function addBlock() {
    blocks = [...blocks, newBlock()];
  }
  function dropBlock(index) {
    blocks = blocks.filter((_, i) => i !== index).map((block) => (block.around?.of === index ? { ...block, around: null } : block.around?.of > index ? { ...block, around: { ...block.around, of: block.around.of - 1 } } : block));
    show = { ...show, sets: show.sets.filter((i) => i !== index).map((i) => (i > index ? i - 1 : i)) };
  }
  const toggleShown = (index) => (show = { ...show, sets: show.sets.includes(index) ? show.sets.filter((i) => i !== index) : [...show.sets, index].sort() });

  /** Ctrl+Enter runs it, from anywhere in the editor, as in Overpass Turbo. */
  function onKey(event) {
    if (event.key !== 'Enter' || !(event.ctrlKey || event.metaKey)) return;
    event.preventDefault();
    if (!running && search.ready && query.trim() && !errors.length) void run();
  }

  /** A shortcut put where the caret stands in the free editor. */
  let area = $state();
  function insert(snippet) {
    const at = area?.selectionStart ?? text.length;
    text = `${text.slice(0, at)}${snippet}${text.slice(area?.selectionEnd ?? at)}`;
  }
  /**
   * To the free editor, to go on by hand: seeded with the guided query when it holds none of the hand's
   * own (empty, or as last seeded); a query written by hand is never written over.
   */
  function toFree() {
    if (mode === 'free') return;
    if (!text.trim() || text === seeded) {
      text = guided;
      seeded = guided;
    }
    mode = 'free';
  }
  let scroller = $state();
  const syncScroll = (event) => {
    if (scroller) {
      scroller.scrollTop = event.currentTarget.scrollTop;
      scroller.scrollLeft = event.currentTarget.scrollLeft;
    }
  };
  const lines = $derived(query.split('\n'));
</script>

<!-- svelte-ignore a11y_no_noninteractive_element_interactions -->
<div class="se dark-surface" role="dialog" aria-label="Overpass script" tabindex="-1" onkeydown={onKey}>
  <header class="se-head">
    <strong>Script</strong>
    <Seg label="How the script is written" size="sm" options={[{ id: 'guided', label: 'Guided', title: 'Build it from blocks' }, { id: 'free', label: 'Free', title: 'Write it as Overpass Turbo does' }]} on={(id) => mode === id} onpick={(id) => (id === 'free' ? toFree() : (mode = 'guided'))} />
    <span class="se-gap"></span>
    <button type="button" class="se-icon" onclick={() => search.closeScript()} title="Close the script" aria-label="Close the script"><Icon name="x" size={14} /></button>
  </header>

  <div class="se-body">
    {#if mode === 'guided'}
      <ol class="se-blocks">
        {#each blocks as block, index (index)}
          <li class="se-block">
            <div class="se-row">
              <span class="se-set mono">.{setName(index)}</span>
              <select class="select" bind:value={block.type} aria-label="What block {index + 1} looks for">
                {#each ELEMENTS as one (one.id)}<option value={one.id}>{one.label}</option>{/each}
              </select>
              <label class="se-check" title="Show these on the map and in the results">
                <input type="checkbox" checked={show.sets.includes(index)} onchange={() => toggleShown(index)} />Show
              </label>
              {#if blocks.length > 1}
                <button type="button" class="se-icon" onclick={() => dropBlock(index)} title="Take this block out" aria-label="Delete block {index + 1}"><Icon name="trash" size={12} /></button>
              {/if}
            </div>
            {#each block.clauses as clause, k (k)}
              <div class="se-row se-clause">
                <input class="input mono" bind:value={clause.key} placeholder="key" aria-label="Block {index + 1} clause {k + 1} key" spellcheck="false" />
                <select class="select" bind:value={clause.op} aria-label="Block {index + 1} clause {k + 1} test">
                  {#each OPS as op (op.id)}<option value={op.id}>{op.label}</option>{/each}
                </select>
                {#if clause.op !== 'exists' && clause.op !== 'missing'}
                  <input class="input mono" bind:value={clause.value} placeholder={clause.op === '~' || clause.op === '!~' ? 'pattern' : clause.op.startsWith('>') || clause.op.startsWith('<') ? 'number' : 'value'} aria-label="Block {index + 1} clause {k + 1} value" spellcheck="false" />
                {/if}
                {#if clause.op === '~' || clause.op === '!~'}
                  <label class="se-check" title="Upper and lower case alike"><input type="checkbox" bind:checked={clause.i} />,i</label>
                {/if}
                <button type="button" class="se-icon" onclick={() => (block.clauses = block.clauses.filter((_, j) => j !== k))} title="Take this clause out" aria-label="Delete clause {k + 1} of block {index + 1}"><Icon name="x" size={11} /></button>
              </div>
            {/each}
            <div class="se-row">
              <button type="button" class="se-add" onclick={() => (block.clauses = [...block.clauses, { key: '', op: '=', value: '', i: false }])}><Icon name="plus" size={11} />A tag</button>
              {#if index > 0}
                <label class="se-check" title="Only those standing near another block's things">
                  <input type="checkbox" checked={Boolean(block.around)} onchange={(event) => (block.around = event.currentTarget.checked ? { of: 0, metres: 300 } : null)} />Around
                </label>
                {#if block.around}
                  <select class="select" bind:value={block.around.of} aria-label="Around which block">
                    {#each blocks.slice(0, index) as _, j (j)}<option value={j}>.{setName(j)}</option>{/each}
                  </select>
                  <input class="input mono se-metres" type="number" min="1" max="10000" bind:value={block.around.metres} aria-label="Around block {index + 1}, metres" />m
                {:else}
                  <span class="se-quiet">inside the area</span>
                {/if}
              {/if}
            </div>
          </li>
        {/each}
      </ol>
      <div class="se-row">
        <button type="button" class="se-add" onclick={addBlock}><Icon name="plus" size={11} />A block</button>
        {#if show.sets.length > 1}
          <Seg label="How the blocks shown are put together" size="sm" options={[{ id: 'union', label: 'Together', title: 'All of them (union)' }, { id: 'difference', label: 'First less the rest', title: 'The first block less the others (difference)' }]} on={(id) => show.as === id} onpick={(id) => (show = { ...show, as: id })} />
        {/if}
      </div>
      <pre class="se-written mono" aria-label="The query it writes">{guided}</pre>
    {:else}
      <div class="se-shortcuts" role="group" aria-label="Overpass Turbo shortcuts">
        {#each SHORTCUTS as one (one.text)}
          <button type="button" class="se-chip mono" title={one.title} onclick={() => insert(one.text)}>{one.text.length > 18 ? '{{style:…}}' : one.text}</button>
        {/each}
      </div>
      <div class="se-code">
        <pre bind:this={scroller} class="se-paint mono" aria-hidden="true">{#each tokens(text) as token, i (i)}<span class="t-{token.kind}">{token.text}</span>{/each}{'\n'}</pre>
        <div class="se-gutter mono" aria-hidden="true">{#each lines as _, i (i)}<span class:bad={badLines.has(i + 1)}>{i + 1}</span>{/each}</div>
        <textarea bind:this={area} class="se-text mono" bind:value={text} onscroll={syncScroll} spellcheck="false" aria-label="The Overpass query" placeholder={'nwr["amenity"="place_of_worship"]({{bbox}});\nout center;'}></textarea>
      </div>
    {/if}

    {#if errors.length}
      <ul class="se-errors" role="alert">
        {#each errors as error, i (i)}<li>{errorText(error)}</li>{/each}
      </ul>
    {:else if checked?.ok && checked.tiles === false && checked.tiles_why}
      <!-- what the map tiles cannot answer, as the runner says it (a country pack, named): one rule, its own -->
      <p class="se-pack" role="note">{checked.tiles_why}</p>
    {/if}

    {#if ran}
      <div class="se-ran" role="status">
        <p>{ran.ok ? `${total.toLocaleString('en-US')} found${ran.truncated ? ', the first shown' : ''}` : 'It did not run'}{ran.took_s ? ` · ${ran.took_s} s` : ''}{ran.source ? ` · ${ran.source}` : ''}</p>
        {#each ran.counts ?? [] as count, i (i)}<p class="se-quiet">{countLine(count)}</p>{/each}
        {#each runNotes(ran) as note, i (i)}<p class="se-quiet">{note}</p>{/each}
        {#if ran.ok}
          <div class="se-row">
            <button type="button" class="se-add" disabled={!ran.csv} onclick={() => copyText(ran.csv, { said: 'CSV copied' })}><Icon name="copy" size={11} />CSV</button>
            <button type="button" class="se-add" onclick={() => copyText(JSON.stringify(ran.elements), { said: 'GeoJSON copied' })}><Icon name="copy" size={11} />GeoJSON</button>
          </div>
        {/if}
      </div>
    {/if}
    {#if failed}<p class="se-bad" role="alert">{failed}</p>{/if}
  </div>

  {#if !search.ready}
    <p class="se-load">Runs on this computer over the loaded area: load the map data first (step 3, Map data).</p>
  {/if}
  <footer class="se-foot">
    {#if running}
      <button type="button" class="btn btn-sm" onclick={stop}><Icon name="x" size={12} />Stop</button>
    {:else}
      <button type="button" class="btn btn-sm" disabled={!search.ready || !query.trim() || errors.length > 0} onclick={run} title={search.ready ? 'Run it over the loaded area, on this computer' : 'Load the map data first'}>
        <Icon name="play" size={12} />Run
      </button>
    {/if}
    <span class="se-gap"></span>
    {#if search.scripting?.onuse}
      <label class="se-kind" title="What the engine reads its results as">
        <span>Read as</span>
        <select class="select" bind:value={kind} aria-label="The kind its results are read as">
          <option value={null} disabled>pick a kind</option>
          {#each GROUND_KINDS as one (one.id)}<option value={one.id}>{one.label}</option>{/each}
        </select>
      </label>
      <button type="button" class="btn btn-sm btn-primary" disabled={!canUse} onclick={use}>Use as a thing</button>
    {/if}
  </footer>
</div>

<style>
  .se {
    position: absolute;
    inset: 0;
    z-index: 8;
    display: flex;
    flex-direction: column;
    background: var(--bg-1);
    color: var(--text-1);
    font-size: var(--fs-xs);
  }
  .se-head,
  .se-foot {
    display: flex;
    align-items: center;
    gap: 8px;
    padding: 8px 10px;
    border-bottom: 1px solid var(--border);
  }
  .se-foot {
    border-top: 1px solid var(--border);
    border-bottom: none;
  }
  .se-gap {
    flex: 1;
  }
  .se-body {
    display: flex;
    flex: 1;
    flex-direction: column;
    gap: 10px;
    min-height: 0;
    padding: 10px;
    overflow: auto;
  }
  .se-blocks {
    display: grid;
    gap: 8px;
    margin: 0;
    padding: 0;
    list-style: none;
  }
  .se-block {
    display: grid;
    gap: 6px;
    padding: 8px;
    border-radius: var(--r-md);
    background: var(--bg-2);
  }
  .se-row {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 6px;
  }
  /* the app's fields stretch to their box: here they sit side by side at their own widths */
  .se-row select,
  .se-row input.input,
  .se-kind select {
    flex: none;
    width: auto;
    min-width: 0;
    height: 26px;
    padding-top: 0;
    padding-bottom: 0;
    font-size: var(--fs-xs);
  }
  .se-row select {
    max-width: 150px;
  }
  .se-clause input.input {
    width: 130px;
  }
  .se-row input.se-metres {
    width: 70px;
  }
  .se-set {
    color: var(--text-3);
  }
  .se-check {
    display: inline-flex;
    align-items: center;
    gap: 4px;
    color: var(--text-2);
  }
  .se-add,
  .se-chip {
    display: inline-flex;
    align-items: center;
    gap: 4px;
    height: 24px;
    padding: 0 8px;
    border: 1px solid var(--border);
    border-radius: var(--r-sm);
    background: transparent;
    color: var(--text-1);
    font: inherit;
    cursor: pointer;
  }
  .se-add:hover,
  .se-chip:hover {
    border-color: var(--border-strong);
  }
  .se-add:disabled {
    opacity: 0.45;
    cursor: default;
  }
  .se-icon {
    display: grid;
    place-items: center;
    width: 24px;
    height: 24px;
    border: none;
    border-radius: var(--r-sm);
    background: transparent;
    color: var(--text-2);
    cursor: pointer;
  }
  .se-icon:hover {
    color: var(--text-1);
  }
  .se-written {
    margin: 0;
    padding: 8px;
    border-radius: var(--r-md);
    background: var(--bg-0);
    color: var(--text-2);
    white-space: pre-wrap;
  }
  .se-shortcuts {
    display: flex;
    flex-wrap: wrap;
    gap: 4px;
  }
  .se-code {
    position: relative;
    flex: 1;
    min-height: 180px;
    border-radius: var(--r-md);
    background: var(--bg-0);
    box-shadow: inset 0 0 0 1px var(--border);
  }
  .se-paint,
  .se-text {
    position: absolute;
    inset: 0 0 0 34px;
    margin: 0;
    padding: 8px;
    border: none;
    font-size: 12px;
    line-height: 18px;
    white-space: pre;
    overflow: auto;
    tab-size: 2;
  }
  .se-paint {
    pointer-events: none;
    color: var(--text-1);
  }
  .se-text {
    resize: none;
    background: transparent;
    color: transparent;
    caret-color: var(--text-1);
    outline: none;
  }
  .se-gutter {
    position: absolute;
    top: 0;
    bottom: 0;
    left: 0;
    display: flex;
    flex-direction: column;
    width: 30px;
    padding: 8px 4px 8px 0;
    color: var(--text-3);
    font-size: 11px;
    line-height: 18px;
    text-align: right;
    overflow: hidden;
  }
  .se-gutter .bad {
    color: var(--danger);
  }
  .se-paint :global(.t-keyword) {
    color: #8fb8ff;
  }
  .se-paint :global(.t-string) {
    color: #a6d98a;
  }
  .se-paint :global(.t-number) {
    color: #f0c27b;
  }
  .se-paint :global(.t-comment) {
    color: var(--text-3);
  }
  .se-paint :global(.t-shortcut),
  .se-paint :global(.t-setting) {
    color: #d7a6ff;
  }
  .se-paint :global(.t-set) {
    color: #7fd3d3;
  }
  .se-errors {
    margin: 0;
    padding: 6px 8px 6px 22px;
    border-radius: var(--r-md);
    background: var(--danger-soft);
    color: var(--text-1);
  }
  .se-ran {
    display: grid;
    gap: 3px;
  }
  .se-ran p {
    margin: 0;
  }
  .se-quiet {
    margin: 0;
    color: var(--text-3);
  }
  .se-bad {
    margin: 0;
    color: var(--danger);
  }
  .se-pack {
    margin: 0;
    color: var(--warn);
    font-size: 11px;
  }
  .se-load {
    margin: 0;
    padding: 6px 10px 0;
    color: var(--text-2);
  }
  .se-kind {
    display: inline-flex;
    align-items: center;
    gap: 6px;
    color: var(--text-2);
    white-space: nowrap;
  }
  .se-kind select {
    width: 130px;
  }
</style>
