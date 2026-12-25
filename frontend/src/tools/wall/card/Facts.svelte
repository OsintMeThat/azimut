<script>
  /**
   * The fields a type has, as lines edited where they stand: what is filled, then what is not
   * behind one press. The vocabulary names them (`engine/entities.py`), so a type that gains a
   * field gains its line here.
   */
  import { entityFields } from '../../../lib/entityTypes.svelte.js';
  import { toast } from '../../../lib/state.svelte.js';
  import InlineText from './InlineText.svelte';
  import SpanField from './SpanField.svelte';

  let {
    wall, entity,
    /** Fields the card shows elsewhere. */
    without = [],
    /** Fields shown even empty: what is worth asking first of this type. */
    first = [],
  } = $props();

  /** What a field is called here, where its own name is a surveyor's. */
  const PLAIN = { radius_m: 'Give or take, in metres', method: 'How it was found' };
  const nameOf = (field) => PLAIN[field.key] ?? field.label;

  const EDITED = new Set(['text', 'longtext', 'url', 'number', 'choice', 'temporal']);
  const fields = $derived(entityFields(entity.type).filter((field) => field.editable !== false && field.form !== false && EDITED.has(field.kind ?? 'text') && !without.includes(field.key)));
  const filled = (field) => entity.attrs?.[field.key] !== undefined && entity.attrs[field.key] !== null && entity.attrs[field.key] !== '';
  let whole = $state(false);
  const shown = $derived(fields.filter((field) => whole || filled(field) || first.includes(field.key)));

  const save = (key, value) => wall.patchEntity(entity.id, { attrs: { [key]: value === '' ? null : value } });
  function number(field, text) {
    if (text === '') return save(field.key, null);
    const value = Number(text);
    if (!Number.isFinite(value)) throw new Error('A number, or nothing when it is not known.');
    return save(field.key, value);
  }
  const pick = (field, value) => save(field.key, value).catch((e) => toast(e.message, 'danger'));
</script>

{#if fields.length}
  <dl>
    {#each shown as field (field.key)}
      <div>
        <dt title={field.hint}>{nameOf(field)}</dt>
        <dd>
          {#if field.kind === 'choice'}
            <select class="select" aria-label={nameOf(field)} value={entity.attrs?.[field.key] ?? ''} onchange={(event) => pick(field, event.currentTarget.value)}>
              <option value="">Not known</option>
              {#each field.options ?? [] as option (option.value)}<option value={option.value}>{option.value.length <= 2 ? `${option.value}, ${option.label.toLowerCase()}` : option.label}</option>{/each}
            </select>
          {:else if field.kind === 'temporal'}
            <SpanField mode="bare" label={nameOf(field)} value={entity.attrs?.[field.key] ?? ''} onsave={(value) => save(field.key, value)} />
          {:else if field.kind === 'number'}
            <InlineText value={filled(field) ? String(entity.attrs[field.key]) : ''} label={nameOf(field)} placeholder="Not known" onsave={(text) => number(field, text)} />
          {:else}
            <InlineText lines={field.kind === 'longtext' ? 2 : 1} value={entity.attrs?.[field.key] ?? ''} label={nameOf(field)} placeholder="Not known" title={field.hint} onsave={(text) => save(field.key, text)} />
          {/if}
        </dd>
      </div>
    {/each}
  </dl>
  {#if !whole && shown.length < fields.length}
    <button type="button" class="rest" onclick={() => (whole = true)}>{shown.length ? 'More to fill in' : 'Say more about it'}: {fields.filter((field) => !shown.includes(field)).map((field) => nameOf(field).toLowerCase()).join(', ')}</button>
  {/if}
{/if}

<style>
  dl { display: grid; gap: 3px; margin: 0; font-size: var(--fs-sm); }
  dl > div { display: grid; grid-template-columns: 96px minmax(0, 1fr); align-items: baseline; gap: 10px; }
  dt { color: var(--text-2); font-size: var(--fs-xs); overflow-wrap: anywhere; }
  dd { min-width: 0; margin: 0; }
  .select { width: 100%; padding: 3px 5px; font-size: var(--fs-sm); }
  .rest { overflow: hidden; width: 100%; padding: 3px 0 0; color: var(--text-3); font-size: var(--fs-xs); text-align: start; text-overflow: ellipsis; white-space: nowrap; cursor: pointer; }
  .rest:hover { color: var(--text-1); text-decoration: underline; }
</style>
