<script>
  /**
   * One thing both changed, asked for what it is: two spots on the map, a passage with its two
   * wordings, two pictures, two values, or one side's deletion against the other's change. The
   * press is always on the thing itself, and each answer names who made it.
   */
  import { alsoDecides, apart, question, readable, removedAnswer } from '../../lib/joinWords.js';
  import { joinPictureUrl } from '../../lib/savesApi.js';
  import JoinLine from './JoinLine.svelte';
  import JoinPictures from './JoinPictures.svelte';
  import JoinPlaces from './JoinPlaces.svelte';
  import KeepBoth from './KeepBoth.svelte';

  let { choice, who, caseId, plan, answer = '', at = '', disabled = false, onanswer } = $props();

  const show = $derived(choice.show?.kind === 'text' ? readable(choice.show) : (choice.show ?? {}));
  const wordings = $derived(show.kind === 'text' ? apart(show.mine.trim(), show.theirs.trim()) : null);
  const heading = $props.id();
  const SIDES = ['mine', 'theirs'];
  const single = $derived(show.kind === 'values' && show.rows.length === 1);
  /** A short wording is set large, as in the passage it comes from; a long one to be read. */
  const long = $derived(show.kind === 'text' && Math.max(show.mine.length, show.theirs.length) > 180);
  const empty = (value) => value === null || value === undefined || value === '';
</script>

{#snippet value(held)}{#if empty(held)}<em>nothing</em>{:else}{held}{/if}{/snippet}

<section class="question" aria-labelledby={heading} inert={disabled}>
  <h3 id={heading}>{#if at}<span class="at">{at}</span>{/if}<bdi>{question(choice, who)}</bdi></h3>

  {#if show.kind === 'position'}
    <JoinPlaces {show} {who} {answer} {onanswer} />
  {:else if show.kind === 'picture'}
    <JoinPictures {who} {answer} {onanswer} name={choice.name}
                  mine={joinPictureUrl(caseId, plan, choice.id, 'mine')} theirs={joinPictureUrl(caseId, plan, choice.id, 'theirs')}
                  both={choice.options.includes('both')} />
  {:else if show.kind === 'text'}
    <div class="text" class:long>
      {#if show.before?.trim()}<p dir="auto">{show.before.trim()}</p>{/if}
      {#each SIDES as side (side)}
        <JoinLine {side} {who} {answer} struck {onanswer} title="Keep this wording">{#if show[side].trim()}{#each wordings[side] as piece, i (i)}<span class:same={piece.same}>{piece.text}</span>{/each}{:else}<em>without this passage</em>{/if}</JoinLine>
      {/each}
      {#if show.after?.trim()}<p class="after" dir="auto">{show.after.trim()}</p>{/if}
    </div>
  {:else if show.kind === 'removed'}
    <div class="short">
      {#each SIDES as side (side)}
        <JoinLine {side} {who} {answer} {onanswer} title={removedAnswer(choice, side, who)}>{removedAnswer(choice, side, who)}</JoinLine>
      {/each}
    </div>
  {:else if single}
    <div class="text">
      <p>{show.rows[0].field}</p>
      {#each SIDES as side (side)}
        <JoinLine {side} {who} {answer} struck {onanswer} title="Keep this">{@render value(show.rows[0][side])}</JoinLine>
      {/each}
    </div>
  {:else}
    <table>
      <thead>
        <tr>
          <td></td>
          {#each SIDES as side (side)}
            <th class:on={answer === side} class:no={Boolean(answer) && answer !== side}>
              <button aria-pressed={answer === side} title="Keep all of this column" onclick={() => onanswer?.(side)}>{who[side]}</button>
            </th>
          {/each}
        </tr>
      </thead>
      <tbody>
        {#each show.rows ?? [] as row (row.field)}
          <tr>
            <th scope="row">{row.field}</th>
            {#each SIDES as side (side)}
              <!-- the column's own button takes the keyboard; the pointer may press the value itself -->
              <!-- svelte-ignore a11y_click_events_have_key_events, a11y_no_noninteractive_element_interactions -->
              <td class="value" class:no={Boolean(answer) && answer !== side} dir="auto" onclick={() => onanswer?.(side)}>{@render value(row[side])}</td>
            {/each}
          </tr>
        {/each}
      </tbody>
    </table>
  {/if}

  {#if alsoDecides(choice)}<p class="more">{alsoDecides(choice)}</p>{/if}

  {#if choice.options.includes('both') && show.kind !== 'picture'}
    <KeepBoth {answer} {onanswer} />
  {/if}
</section>

<style>
  .question { display: flex; flex-direction: column; min-width: 0; min-height: 0; }
  h3 { margin: 0 0 10px; font-size: 0.98rem; font-weight: 600; line-height: 1.4; overflow-wrap: anywhere; }
  .at { margin-right: 10px; color: var(--text-2); font-size: var(--fs-sm); font-variant-numeric: tabular-nums; font-weight: 400; }
  .text, .short { max-width: 940px; }
  .text { font-size: 1.12rem; line-height: 1.55; }
  .text.long { font-size: var(--fs-md); }
  .text p { margin: 0 0 10px; color: var(--text-2); white-space: pre-wrap; overflow-wrap: anywhere; }
  .text .after { margin: 10px 0 0; }
  /* the words both have step back behind the ones that differ */
  .same { color: var(--text-2); }
  :global(.no) .same { color: inherit; }
  em { color: var(--text-2); font-size: var(--fs-md); font-style: normal; }
  .more { margin: 12px 0 0; color: var(--text-1); font-size: var(--fs-sm); }

  table { width: 100%; max-width: 1100px; border-collapse: collapse; font-size: var(--fs-md); table-layout: fixed; }
  thead td, th[scope='row'] { width: 150px; }
  thead th { padding: 0; text-align: left; }
  thead button { width: 100%; padding: 8px 12px 8px 0; color: var(--text-2); font-size: var(--fs-sm); text-align: left; }
  thead button:hover { color: var(--text-1); }
  thead button:focus-visible { outline: 2px solid var(--accent); }
  thead .on button, thead .on button:hover { color: var(--picked, var(--accent)); font-weight: 600; }
  tbody tr { border-top: 1px solid var(--border); }
  tbody tr:last-child { border-bottom: 1px solid var(--border); }
  th[scope='row'] { padding: 11px 12px 11px 0; color: var(--text-2); font-size: var(--fs-sm); font-weight: 400; text-align: left; vertical-align: baseline; }
  .value { padding: 11px 12px 11px 0; cursor: pointer; overflow-wrap: anywhere; vertical-align: baseline; }
  .value.no { color: var(--text-3); text-decoration: line-through; }

</style>
