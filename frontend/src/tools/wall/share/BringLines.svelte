<script>
  /**
   * A file against the case, line by line: what may be the same thing, where the two disagree,
   * what is new, and what the case already holds.
   */
  import EntityFinder from '../../../components/EntityFinder.svelte';
  import Icon from '../../../components/Icon.svelte';
  import { many } from '../../../lib/wall/cardFacts.js';
  import { answerOf, factWords, leftOut, missing, sections } from '../../../lib/wall/share.js';
  import Face from '../Face.svelte';

  let { caseId, lines, left = [], choices, onchoose, onmatch } = $props();

  /** How many lines of one part are drawn before the rest is asked for. */
  const PAGE = 60;
  let shown = $state({ things: PAGE, facts: PAGE, more: PAGE });
  /** The line whose match is being looked for by hand. */
  let finding = $state('');

  const parts = $derived(sections(lines));
  const out = $derived(leftOut(lines, choices));
  const things = $derived(parts.fresh.filter((line) => line.kind === 'thing'));
  const facts = $derived(parts.fresh.filter((line) => line.kind !== 'thing'));
  const known = $derived(parts.same.filter((line) => line.kind === 'thing'));

  const every = (list) => list.every((line) => answerOf(line, choices) === 'add');
  const some = (list) => list.some((line) => answerOf(line, choices) === 'add');
  const setAll = (list, pick) => onchoose(Object.fromEntries(list.filter((line) => line.choices.includes(pick)).map((line) => [line.id, pick])));
  const flip = (line) => onchoose({ [line.id]: answerOf(line, choices) === 'add' ? 'leave' : 'add' });
  const mixed = (node, list) => {
    const set = (now) => (node.indeterminate = some(now) && !every(now));
    set(list);
    return { update: set };
  };
  function found(line, entity) {
    finding = '';
    onmatch(line, entity.id);
  }
</script>

{#snippet finder(line)}
  {#if finding === line.id}
    <div class="finder"><EntityFinder {caseId} types={[line.type]} label="Find {line.title} in the case" onpick={(entity) => found(line, entity)} onclose={() => (finding = '')} /></div>
  {/if}
{/snippet}

{#snippet heading(title, hint, list = null)}
  <h4>
    {#if list}<label title="All of them"><input type="checkbox" checked={every(list)} use:mixed={list} onchange={(event) => setAll(list, event.currentTarget.checked ? 'add' : 'leave')} />{title}</label>{:else}{title}{/if}
    <small>{hint}</small>
  </h4>
{/snippet}

{#snippet rest(part, list)}
  {#if list.length > shown[part]}
    <button type="button" class="further" onclick={() => (shown[part] += PAGE * 5)}>Show {Math.min(PAGE * 5, list.length - shown[part])} more of {list.length}</button>
  {/if}
{/snippet}

{#if parts.unsure.length}
  <section>
    {@render heading('Is it the same?', 'you say')}
    {#each parts.unsure as line (line.id)}
      <div class="row ask">
        <Face entity={{ type: line.type, label: line.title }} size={34} />
        <span class="said"><strong dir="auto">{line.title}</strong><small>{line.why}: <span dir="auto">{line.ours.label}</span></small></span>
        <span class="acts">
          <button type="button" class="btn btn-sm" onclick={() => onmatch(line, line.ours.id)}>It is {line.ours.label === line.title ? 'the same' : line.ours.label}</button>
          <button type="button" class="btn btn-sm" onclick={() => onmatch(line, null)}>{line.type === 'person' ? 'Somebody else' : 'Another one'}</button>
          <button type="button" class="btn btn-ghost btn-sm" aria-expanded={finding === line.id} onclick={() => (finding = finding === line.id ? '' : line.id)}>Choose…</button>
        </span>
      </div>
      {@render finder(line)}
    {/each}
  </section>
{/if}

{#if parts.clash.length}
  <section>
    <h4>
      They disagree <small>you choose</small>
      {#if parts.clash.length > 2}
        <span class="all">For all
          {#each [['mine', 'Yours'], ['theirs', 'Theirs']] as [pick, label] (pick)}
            <button type="button" class="btn btn-ghost btn-sm" onclick={() => setAll(parts.clash, pick)}>{label}</button>
          {/each}
        </span>
      {/if}
    </h4>
    {#each parts.clash as line (line.id)}
      <div class="clash" role="radiogroup" aria-label={line.title}>
        <strong dir="auto">{line.title}</strong>
        <div>
          {#each [['mine', 'Yours', line.yours], ['theirs', 'Theirs', line.theirs]] as [pick, label, side] (pick)}
            <button type="button" role="radio" aria-checked={choices[line.id] === pick} class="side" class:on={choices[line.id] === pick} onclick={() => onchoose({ [line.id]: pick })}>
              <small>{label}</small><b dir="auto">{side.text}</b><span dir="auto">{factWords(side) || (line.kind === 'field' ? '' : 'No date, no source')}</span>
            </button>
          {/each}
          {#if line.choices.includes('both')}
            <button type="button" role="radio" aria-checked={choices[line.id] === 'both'} class="side" class:on={choices[line.id] === 'both'} onclick={() => onchoose({ [line.id]: 'both' })}>
              <b>Keep both</b><span>As two statements that contradict each other</span>
            </button>
          {:else}
            <p>{line.text}</p>
          {/if}
        </div>
      </div>
    {/each}
  </section>
{/if}

{#if things.length}
  <section>
    {@render heading('New', 'not in your case', things)}
    {#each things.slice(0, shown.things) as line (line.id)}
      {@const adding = answerOf(line, choices) === 'add'}
      <div class="row" class:off={!adding}>
        <input type="checkbox" checked={adding} aria-label="Add {line.title}" onchange={() => flip(line)} />
        <Face entity={{ type: line.type, label: line.title }} size={30} />
        <span class="said"><strong dir="auto">{line.title}</strong>{#if line.text}<small dir="auto">{line.text}</small>{/if}</span>
        <button type="button" class="btn btn-ghost btn-sm quiet" aria-expanded={finding === line.id} title="Match it with something of the case" onclick={() => (finding = finding === line.id ? '' : line.id)}>Already here?</button>
      </div>
      {@render finder(line)}
    {/each}
    {@render rest('things', things)}
  </section>
{/if}

{#if facts.length}
  <section>
    {@render heading('New ties and dates', 'what the file says of them', facts)}
    {#each facts.slice(0, shown.facts) as line (line.id)}
      {@const gone = missing(line, out)}
      {@const adding = !gone && answerOf(line, choices) === 'add'}
      <label class="row" class:off={!adding}>
        <input type="checkbox" checked={adding} disabled={Boolean(gone)} onchange={() => flip(line)} />
        <span class="said"><strong dir="auto">{line.title}</strong><small dir="auto">{gone ? `Left out with ${gone}` : [factWords(line.theirs), line.why].filter(Boolean).join(' · ')}</small></span>
      </label>
    {/each}
    {@render rest('facts', facts)}
  </section>
{/if}

{#if parts.more.length}
  <section>
    {@render heading('Already here, with more to say', 'fills what is empty, changes nothing', parts.more)}
    {#each parts.more.slice(0, shown.more) as line (line.id)}
      {@const adding = answerOf(line, choices) === 'add'}
      <div class="row" class:off={!adding}>
        <input type="checkbox" checked={adding} aria-label="{line.text} to {line.ours.label}" onchange={() => flip(line)} />
        <Face entity={{ type: line.type, label: line.ours.label }} size={30} />
        <span class="said"><strong dir="auto">{line.ours.label}</strong><small dir="auto">{line.why} · {line.text}</small></span>
        <button type="button" class="btn btn-ghost btn-sm quiet" onclick={() => onmatch(line, null)}>Not the same</button>
      </div>
    {/each}
    {@render rest('more', parts.more)}
  </section>
{/if}

{#if parts.same.length}
  <details>
    <summary><Icon name="chevronRight" size={13} />{many(parts.same.length, 'line')} your case already holds</summary>
    {#each known.slice(0, 500) as line (line.id)}
      <div class="row plain">
        <Icon name="check" size={13} />
        <span class="said"><strong dir="auto">{line.title}</strong><small dir="auto">{line.why}{line.ours.label === line.title ? '' : `: ${line.ours.label}`}</small></span>
        <button type="button" class="btn btn-ghost btn-sm quiet" onclick={() => onmatch(line, null)}>Not the same</button>
      </div>
    {/each}
    {#each parts.same.filter((line) => line.kind !== 'thing').slice(0, 500) as line (line.id)}
      <div class="row plain"><Icon name="check" size={13} /><span class="said"><strong dir="auto">{line.title}</strong></span></div>
    {/each}
  </details>
{/if}

{#if left.length}
  <p class="unread">Not read: {left.map((row) => `${row.count} ${row.what}`).join(', ')}.</p>
{/if}

<style>
  section {
    margin-bottom: 20px;
  }
  h4 {
    position: sticky;
    z-index: 1;
    top: 0;
    display: flex;
    align-items: center;
    gap: 9px;
    margin: 0 0 6px;
    padding: 4px 0;
    background: var(--bg-1);
    color: var(--text-1);
    font-size: var(--fs-sm);
    font-weight: 650;
  }
  h4 label {
    display: flex;
    align-items: center;
    gap: 10px;
    padding-left: 10px;
    cursor: pointer;
  }
  h4 small {
    color: var(--text-2);
    font-size: var(--fs-xs);
    font-weight: 400;
  }
  .all {
    display: flex;
    align-items: center;
    gap: 3px;
    margin-left: auto;
    color: var(--text-2);
    font-size: var(--fs-xs);
    font-weight: 400;
  }
  input[type='checkbox'] {
    flex: none;
    margin: 0;
  }
  .row {
    display: flex;
    align-items: center;
    gap: 11px;
    min-height: 34px;
    padding: 6px 10px;
    border-bottom: 1px solid var(--border);
  }
  .row.ask {
    flex-wrap: wrap;
  }
  label.row {
    cursor: pointer;
  }
  .said {
    flex: 1;
    min-width: 180px;
  }
  .said strong {
    display: block;
    color: var(--text-1);
    font-size: var(--fs-sm);
    font-weight: 550;
    overflow-wrap: anywhere;
  }
  .said small {
    display: block;
    color: var(--text-2);
    font-size: var(--fs-xs);
    overflow-wrap: anywhere;
  }
  .row.off .said,
  .row.off > :global(.face) {
    opacity: 0.5;
  }
  .acts {
    display: flex;
    flex-wrap: wrap;
    gap: 6px;
  }
  .quiet {
    color: var(--text-2);
  }
  .finder {
    margin: 6px 0 10px 40px;
    padding: 10px;
    border: 1px solid var(--border-strong);
    border-radius: var(--r-md);
    background: var(--bg-1);
  }
  .clash {
    margin-bottom: 8px;
    padding: 10px;
    border: 1px solid var(--border);
    border-radius: var(--r-md);
    background: var(--bg-2);
  }
  .clash > strong {
    display: block;
    margin-bottom: 8px;
    color: var(--text-1);
    font-size: var(--fs-sm);
    font-weight: 600;
  }
  .clash > div {
    display: grid;
    grid-template-columns: 1fr 1fr 0.8fr;
    gap: 8px;
  }
  .side {
    display: flex;
    flex-direction: column;
    gap: 2px;
    padding: 8px 11px;
    border: 1px solid var(--border-strong);
    border-radius: var(--r-md);
    background: var(--bg-1);
    color: var(--text-2);
    font-size: var(--fs-xs);
    text-align: left;
    cursor: pointer;
  }
  .side:hover {
    border-color: var(--text-2);
  }
  .side.on {
    border-color: var(--accent);
    background: var(--accent-soft);
  }
  .side b {
    color: var(--text-1);
    font-size: var(--fs-sm);
    font-weight: 600;
    overflow-wrap: anywhere;
  }
  .side small {
    font-size: var(--fs-xs);
  }
  .clash p {
    align-self: center;
    margin: 0;
    padding: 0 11px;
    color: var(--text-2);
    font-size: var(--fs-xs);
  }
  .further {
    margin: 8px 10px;
    padding: 0;
    border: 0;
    background: none;
    color: var(--text-2);
    font-size: var(--fs-xs);
    text-decoration: underline;
    text-underline-offset: 3px;
    cursor: pointer;
  }
  .further:hover {
    color: var(--text-1);
  }
  summary {
    display: flex;
    align-items: center;
    gap: 7px;
    padding: 6px 0;
    color: var(--text-2);
    font-size: var(--fs-sm);
    list-style: none;
    cursor: pointer;
  }
  summary::-webkit-details-marker {
    display: none;
  }
  summary:hover {
    color: var(--text-1);
  }
  details[open] summary :global(svg) {
    transform: rotate(90deg);
  }
  .plain {
    color: var(--ok);
  }
  .unread {
    margin: 14px 0 0;
    color: var(--text-2);
    font-size: var(--fs-xs);
  }
  @media (max-width: 760px) {
    .clash > div {
      grid-template-columns: minmax(0, 1fr);
    }
  }
</style>
