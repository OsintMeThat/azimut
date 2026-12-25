<script>
  /** What changed for a thing, as dated lines. A date pressed reads the wall at that day. */
  import { dayText, historyOfThing, lineOf } from '../../../lib/wall/cardFacts.js';

  let { wall, id } = $props();

  const lines = $derived(historyOfThing(wall.facts, id));
  const attrs = $derived(wall.entity(id)?.attrs);
  const standing = (line) => (line.from ?? -Infinity) <= wall.day && (line.to === null || wall.day <= line.to);
</script>

<ol>
  {#each lines as line (line.key)}
    {@const said = lineOf(line, attrs)}
    <li class:on={standing(line)} class:ahead={line.day > wall.day}>
      <button type="button" class="day" title="Read the wall at this day" onclick={() => wall.setDay(line.day)}>{dayText(line.day)}</button>
      <button type="button" class="what" title={line.statement ? 'See how it is known' : 'Open it'} onclick={() => wall.pick(line.statement ? 'statement' : 'link', line.statement ?? line.link)}>
        <span>{said.lead}{#if said.other || said.name}{' '}<b dir="auto">{said.name ?? wall.nameOf(said.other)}</b>{/if}{#if said.after}, {said.after}{/if}</span>
        {#if line.from === null}<small>until then</small>{:else if line.to !== null}<small>until {dayText(line.to)}</small>{/if}
      </button>
    </li>
  {/each}
</ol>

<style>
  ol { display: grid; margin: 0; padding: 0; list-style: none; }
  li { position: relative; display: grid; grid-template-columns: 82px minmax(0, 1fr); gap: 8px; padding: 4px 0 4px 13px; font-size: var(--fs-sm); }
  li::before { content: ''; position: absolute; left: 3px; top: 0; bottom: 0; width: 1px; background: var(--border-strong); }
  li:first-child::before { top: 12px; }
  li:last-child::before { bottom: calc(100% - 12px); }
  li::after { content: ''; position: absolute; left: 0; top: 9px; width: 7px; height: 7px; border-radius: 50%; background: var(--bg-3); box-shadow: 0 0 0 1px var(--border-strong); }
  li.on::after { background: var(--accent); box-shadow: none; }
  li.ahead { opacity: 0.6; }
  button { padding: 0; font-size: inherit; text-align: start; cursor: pointer; }
  .day { align-self: start; color: var(--text-2); font-size: var(--fs-xs); line-height: 1.55; font-variant-numeric: tabular-nums; }
  .day:hover { color: var(--accent); text-decoration: underline; }
  .what { color: var(--text-2); line-height: 1.35; overflow-wrap: anywhere; }
  .what b { color: var(--text-1); font-weight: 600; }
  .what small { display: block; color: var(--text-3); font-size: var(--fs-xs); }
  .what:hover b { text-decoration: underline; }
</style>
