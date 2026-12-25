<script>
  /**
   * A line of text read as text and edited where it stands: pressed, it is a field; left, it is
   * saved. Enter saves, Escape puts back what was there. A save the case refuses keeps what was
   * typed and says why, and what is typed while one is on its way stays. Its card shut meanwhile,
   * it is saved all the same, and a refusal is said in a message.
   */
  import { onDestroy } from 'svelte';
  import { toast } from '../../../lib/state.svelte.js';
  import { inTurn } from '../../../lib/wall/inTurn.js';

  let { value = '', label, placeholder = '', lines = 1, required = '', title = undefined, onsave } = $props();

  let draft = $state(null);
  let error = $state('');
  const shown = $derived(draft ?? value ?? '');

  let gone = false;
  onDestroy(() => { gone = true; });
  const refused = (why) => { if (gone) toast(why, 'danger'); else error = why; };
  /** What the save just before kept, which the field was not told yet when it was left. */
  let kept = null;
  const save = inTurn(async ({ typed, held }, first) => {
    if (first) kept = null;
    const next = typed.trim();
    if (next === (kept ?? held).trim()) {
      if (draft === typed) draft = null;
      error = '';
      return;
    }
    if (!next && required) return refused(required);
    error = '';
    try {
      await onsave?.(next);
      kept = next;
      if (draft === typed) draft = null;
    } catch (e) {
      refused(e.message);
    }
  });
  const left = () => { if (draft !== null) void save({ typed: draft, held: value ?? '' }); };
  function key(event) {
    if (event.key === 'Enter' && (lines === 1 || event.ctrlKey || event.metaKey)) {
      event.preventDefault();
      event.currentTarget.blur();
    } else if (event.key === 'Escape' && draft !== null) {
      event.stopPropagation();
      draft = null;
      error = '';
      event.currentTarget.blur();
    }
  }
</script>

<span class="inline" class:long={lines > 1}>
  {#if lines > 1}
    <textarea class="field" rows={lines} dir="auto" aria-label={label} aria-invalid={Boolean(error)} {placeholder} {title} value={shown}
      oninput={(event) => (draft = event.currentTarget.value)} onblur={left} onkeydown={key}></textarea>
  {:else}
    <input class="field" type="text" dir="auto" autocomplete="off" aria-label={label} aria-invalid={Boolean(error)} {placeholder} {title} value={shown}
      oninput={(event) => (draft = event.currentTarget.value)} onblur={left} onkeydown={key} />
  {/if}
  {#if error}<span class="bad" role="alert">{error}</span>{/if}
</span>

<style>
  .inline { display: grid; gap: 2px; min-width: 0; font: inherit; }
  .field {
    width: 100%;
    min-width: 0;
    margin: 0;
    padding: 2px 5px;
    margin-inline-start: -6px;
    border: 1px solid transparent;
    border-radius: var(--r-sm);
    background: none;
    color: inherit;
    font: inherit;
    line-height: 1.35;
    text-overflow: ellipsis;
    transition: background var(--motion-hover) var(--ease), border-color var(--motion-hover) var(--ease);
  }
  textarea.field { display: block; resize: none; field-sizing: content; max-height: 12lh; }
  .field::placeholder { color: var(--text-3); opacity: 1; font-weight: 400; }
  .field:hover { background: var(--bg-3); }
  .field:focus { border-color: var(--accent); outline: none; background: var(--bg-2); }
  .field[aria-invalid='true'] { border-color: var(--danger); }
  .bad { color: var(--danger); font-size: var(--fs-xs); font-weight: 400; line-height: 1.35; }
</style>
