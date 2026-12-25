<script>
  /**
   * What kind of tie an edge states, where its verb takes a word: *sister*, *accountant*,
   * or one of a closed list when the word changes how the tie is read (*lives at*).
   *
   * Drawn because the registry declares it (`relationQualifier`), never because an edge
   * happens to carry one. `live` answers each keystroke, for a form that is saved whole;
   * otherwise the word is given once, when it is done.
   */
  import { relationQualifier, relationQualifiers } from '../lib/relations.svelte.js';

  let {
    type,
    /** The type of the entity the edge runs from: a company has no home. */
    subjectType = '',
    value = '',
    disabled = false,
    live = false,
    onset,
  } = $props();

  const label = $derived(relationQualifier(type));
  const kinds = $derived(relationQualifiers(type, subjectType));
  const say = (event) => onset(event.currentTarget.value.trim());
  /** What the field reads while it answers each keystroke: the space before the next word is there to stay. */
  let typed = $state(null);
  const shown = $derived(typed !== null && typed.trim() === (value ?? '') ? typed : value);
  function write(event) {
    typed = event.currentTarget.value;
    say(event);
  }
</script>

{#if kinds.length}
  <select class="select nature" class:set={Boolean(value)} {value} title={label} {disabled} onchange={say}>
    {#each kinds as kind (kind.value)}
      <option value={kind.value}>{kind.name}</option>
    {/each}
  </select>
{:else if label}
  <input class="input nature" class:set={Boolean(value)} value={shown} placeholder={label} title={label}
    maxlength="200" dir="auto" {disabled} oninput={live ? write : undefined} onchange={live ? undefined : say} />
{/if}

<style>
  /* Sized to a word, because a word is what it holds: wide enough for "business
     partner", narrow enough that nobody mistakes it for a notes box. */
  .nature {
    flex: 0 1 auto;
    width: 14ch;
    min-width: 0;
    max-width: 100%;
    padding: 3px 9px;
    color: var(--text-3);
    font-size: var(--fs-xs);
    line-height: 16px;
  }
  select.nature { width: auto; padding-right: 22px; }
  .nature.set { color: var(--text-1); }
</style>
