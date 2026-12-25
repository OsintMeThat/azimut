<script>
  /**
   * What a tie says, pressed to say it better: the readings the case knows for these two, or words
   * of one's own, or the same turned round. The days, the sources and how sure all stay.
   */
  import { toast } from '../../../lib/state.svelte.js';
  import { reread } from '../../../lib/wall/cardActs.js';
  import { endsFor } from '../../../lib/wall/cardOffers.js';
  import { STATES } from '../../../lib/wall/day.js';
  import { filed } from '../../../lib/wall/peopleWords.js';
  import TieWords from '../people/TieWords.svelte';

  let { wall, tie, words, class: className = '' } = $props();

  let button = $state();
  let at = $state(null);
  const end = (id) => {
    const entity = wall.entity(id);
    return entity ? { id, type: entity.type, label: entity.label } : null;
  };
  // read the way the case's verb runs: "leads" goes from the person, whoever the statement is about
  const swapped = $derived(STATES[tie.states]?.subject === 'to');
  const from = $derived(end(swapped ? tie.target : tie.subject));
  const to = $derived(end(swapped ? tie.subject : tie.target));
  const turns = $derived(Boolean(tie.states && from && to && (!STATES[tie.states].both || tie.nature)) && STATES[tie.states].link
    && endsFor(wall.entity(tie.target).type, tie.states, 'out').includes(wall.entity(tie.subject).type));

  function open() {
    const box = button.getBoundingClientRect();
    at = { x: box.left, y: box.bottom + 4 };
  }
  async function say(next) {
    at = null;
    try {
      await reread(wall, tie, next);
    } catch (e) {
      toast(e.message, 'danger');
    }
    button?.focus();
  }
  function pick({ reading }) {
    // asked with a day so that it answers as a statement whenever the case has one saying it
    const { statement, link } = filed(reading, from, to, 'any');
    if (statement) return say({ states: statement.states, subject: statement.about, target: statement.joins ?? statement.at, value: statement.value ?? null });
    return say(link);
  }
</script>

{#if from && to}
  <button type="button" class={className} bind:this={button} aria-haspopup="dialog" title="Say it another way" onclick={open}>{words}</button>
{:else}<span class={className}>{words}</span>{/if}
{#if at}
  <TieWords {from} {to} {at} since={false} dated={tie.kind === 'statement'} onpick={pick}
    onturn={turns ? () => say({ states: tie.states, subject: tie.target, target: tie.subject, value: tie.nature }) : null} onclose={() => (at = null)} />
{/if}

<style>
  button { padding: 0; border-bottom: 1px dashed var(--border-strong); color: var(--text-2); font: inherit; cursor: pointer; }
  button:hover { border-bottom-style: solid; color: var(--text-1); }
</style>
