<script>
  /**
   * A case's password: typed twice, or once in clear. `password` stays empty until it can be used,
   * so a press beside it waits on that alone. `known` asks for one that exists already, once.
   */
  import Icon from '../Icon.svelte';

  /** `format.MIN_PASSWORD`, which the server holds to as well. */
  const LEAST = 8;

  let {
    password = $bindable(''),
    known = false,
    label = 'Password for this case',
    warning = 'Without it nobody can open the save, not even you.',
  } = $props();

  const id = $props.id();
  let first = $state('');
  let again = $state('');
  let shown = $state(false);
  let left = $state(false); // a field was left once: what is wrong may be said

  const short = $derived(first.length > 0 && first.length < LEAST);
  const apart = $derived(!shown && again.length > 0 && again !== first);
  const wrong = $derived(known || !left ? '' : short ? `${LEAST} characters at least.` : apart ? 'The two are not the same.' : '');

  $effect(() => {
    password = known ? first : first.length >= LEAST && (shown || again === first) ? first : '';
  });
</script>

<label class="lab" for="{id}-first">{label}</label>
<div class="field-with-act">
  <!-- svelte-ignore a11y_autofocus -->
  <input id="{id}-first" class="input" type={shown ? 'text' : 'password'} bind:value={first} autocomplete={known ? 'current-password' : 'new-password'}
         spellcheck="false" maxlength="1024" autofocus title={known ? 'The one this case was saved with' : `${LEAST} characters or more`}
         aria-describedby="{id}-said" onblur={() => (left = left || first.length > 0)} />
  <button type="button" class="field-act" title={shown ? 'Hide the password' : 'Show the password'} aria-label="Show the password"
          aria-pressed={shown} onclick={() => (shown = !shown)}><Icon name={shown ? 'eyeOff' : 'eye'} size={14} /></button>
</div>
{#if !known && !shown}
  <label class="lab" for="{id}-again">The same again</label>
  <input id="{id}-again" class="input" type="password" bind:value={again} autocomplete="new-password" spellcheck="false" maxlength="1024"
         title="To be sure of what was typed" aria-describedby="{id}-said" onblur={() => (left = left || again.length > 0)} />
{/if}
<p class="said" class:wrong id="{id}-said" role={wrong ? 'alert' : undefined}>{wrong || (known ? '' : warning)}</p>

<style>
  .lab {
    display: block;
    margin: 14px 0 5px;
    color: var(--text-2);
    font-size: var(--fs-xs);
  }
  .field-with-act + .lab {
    margin-top: 9px;
  }
  .said {
    margin-top: 6px;
    color: var(--text-2);
    font-size: var(--fs-xs);
    line-height: 1.5;
  }
  .said:empty {
    display: none;
  }
  .wrong {
    color: var(--danger);
  }
</style>
