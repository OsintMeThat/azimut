<script>
  /**
   * A proof's watermarks, as many as wanted (lib/proofWatermark.js): a row for each,
   * opened one at a time, and Add watermark under them. Geo Proof's Style tab and the
   * template editor both use it, so the same setting says the same thing everywhere.
   *
   * `watermarks` is the list as stored; every change hands a new one to `onchange`.
   * `handle` is the Settings handle a new watermark's words start from; `logoReady`
   * says whether a logo is saved to use.
   */
  import {
    WATERMARK_ANGLE, WATERMARK_HELP as HELP, WATERMARK_KINDS, WATERMARK_MAX, WATERMARK_OPACITY,
    WATERMARK_SIZE, WATERMARK_SPACING, WATERMARK_TEXT_MAX, newWatermark, watermarkName,
  } from '../lib/proofWatermark.js';
  import Icon from './Icon.svelte';

  let { watermarks = [], onchange, handle = '', logoReady = false } = $props();

  let open = $state(null); // the id of the row whose settings show

  const full = $derived(watermarks.length >= WATERMARK_MAX);

  function add() {
    if (full) return;
    const mark = newWatermark({ text: handle?.trim() || 'DRAFT' });
    onchange([...watermarks, mark]);
    open = mark.id;
  }
  function remove(id) {
    onchange(watermarks.filter((mark) => mark.id !== id));
    if (open === id) open = null;
  }
  function set(id, patch) {
    onchange(watermarks.map((mark) => (mark.id === id ? { ...mark, ...patch } : mark)));
  }
  const number = (id, key) => (event) => {
    const value = Number(event.currentTarget.value);
    if (Number.isFinite(value)) set(id, { [key]: value });
  };
  // A slider's far end, past it when a watermark already holds more, so the thumb never jumps.
  const reach = (limit, value) => Math.max(limit, Number(value) || 0);
</script>

<div class="wml">
  {#each watermarks as mark (mark.id)}
    <div class="wml-item" class:open={open === mark.id}>
      <div class="wml-head">
        <button type="button" class="wml-toggle" aria-expanded={open === mark.id}
          onclick={() => (open = open === mark.id ? null : mark.id)}>
          <Icon name={open === mark.id ? 'chevronDown' : 'chevronRight'} size={12} />
          <span class="wml-name" class:empty={mark.kind === 'text' && !mark.text.trim()}>{watermarkName(mark)}</span>
          <span class="wml-how">{mark.tile ? 'Repeat' : 'Once'}</span>
        </button>
        <button type="button" class="wml-remove" title={HELP.remove} aria-label="Remove watermark"
          onclick={() => remove(mark.id)}><Icon name="trash" size={12} /></button>
      </div>
      {#if open === mark.id}
        <div class="wml-body">
          <div class="wml-seg" role="radiogroup" aria-label="Watermark kind" title={HELP.kind}>
            {#each WATERMARK_KINDS as kind (kind.id)}
              <button type="button" role="radio" aria-checked={mark.kind === kind.id} class:on={mark.kind === kind.id}
                disabled={kind.id === 'logo' && !logoReady && mark.kind !== 'logo'}
                onclick={() => set(mark.id, { kind: kind.id })}>{kind.label}</button>
            {/each}
          </div>
          {#if mark.kind === 'text'}
            <input class="wml-text" type="text" value={mark.text} maxlength={WATERMARK_TEXT_MAX}
              placeholder="Words to print" aria-label="Watermark words" title={HELP.text}
              oninput={(e) => set(mark.id, { text: e.currentTarget.value })} />
          {:else if !logoReady}
            <p class="wml-hint warn"><Icon name="alert" size={12} /> No logo saved yet. Add one in Settings → Publishing.</p>
          {/if}
          <div class="wml-seg" role="radiogroup" aria-label="How it is laid" title={HELP.repeat}>
            <button type="button" role="radio" aria-checked={mark.tile} class:on={mark.tile}
              onclick={() => set(mark.id, { tile: true })}>Repeat</button>
            <button type="button" role="radio" aria-checked={!mark.tile} class:on={!mark.tile}
              onclick={() => set(mark.id, { tile: false })}>Once</button>
          </div>
          <label class="wml-slider" title={HELP.size}>
            <span>Size</span>
            <input type="range" min={WATERMARK_SIZE.min} max={reach(200, mark.size)} step="1" value={mark.size}
              oninput={number(mark.id, 'size')} />
            <span class="wml-val">{Math.round(mark.size)}</span>
          </label>
          <label class="wml-slider" title={HELP.opacity}>
            <span>Opacity</span>
            <input type="range" min={WATERMARK_OPACITY.min} max={WATERMARK_OPACITY.max} step="0.01" value={mark.opacity}
              oninput={number(mark.id, 'opacity')} />
            <span class="wml-val">{Math.round(mark.opacity * 100)}%</span>
          </label>
          <label class="wml-slider" title={HELP.angle}>
            <span>Angle</span>
            <input type="range" min={WATERMARK_ANGLE.min} max={WATERMARK_ANGLE.max} step="1" value={mark.angle}
              oninput={number(mark.id, 'angle')} />
            <span class="wml-val">{Math.round(mark.angle)}°</span>
          </label>
          {#if mark.tile}
            <label class="wml-slider" title={HELP.spacing}>
              <span>Spacing</span>
              <input type="range" min={WATERMARK_SPACING.min} max={WATERMARK_SPACING.max} step="0.1" value={mark.spacing}
                oninput={number(mark.id, 'spacing')} />
              <span class="wml-val">{mark.spacing.toFixed(1)}</span>
            </label>
          {/if}
          {#if mark.kind === 'text'}
            <label class="wml-slider" title={HELP.colour}>
              <span>Colour</span>
              <input class="wml-well" type="color" value={mark.color} aria-label="Watermark colour"
                oninput={(e) => set(mark.id, { color: e.currentTarget.value })} />
            </label>
          {/if}
          {#if !mark.tile}
            <p class="wml-hint">Drag it on the proof to place it.</p>
          {/if}
        </div>
      {/if}
    </div>
  {/each}
  <button type="button" class="wml-add" title={HELP.add} disabled={full} onclick={add}>
    <Icon name="plus" size={13} /> Add watermark
  </button>
  {#if full}
    <p class="wml-hint">A proof holds {WATERMARK_MAX} watermarks at most.</p>
  {:else if !watermarks.length}
    <p class="wml-hint">Your handle or your logo over the whole proof, so a crop cannot take it off.</p>
  {/if}
</div>

<style>
  .wml { display: flex; flex-direction: column; gap: 5px; }
  .wml-item {
    border: 1px solid var(--border);
    border-radius: var(--r-sm, 4px);
    background: var(--bg-1);
  }
  .wml-item.open { border-color: color-mix(in srgb, var(--accent) 45%, var(--border)); }
  .wml-head { display: flex; align-items: center; }
  .wml-toggle {
    flex: 1;
    min-width: 0;
    display: flex;
    align-items: center;
    gap: 6px;
    padding: 6px 7px;
    background: none;
    border: 0;
    color: var(--text-1);
    font-size: var(--fs-xs);
    text-align: left;
    cursor: pointer;
  }
  .wml-name { flex: 1; min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; font-weight: 600; }
  .wml-name.empty { color: var(--text-3); font-weight: 400; font-style: italic; }
  .wml-how { color: var(--text-3); }
  .wml-remove {
    display: flex;
    padding: 6px 8px;
    background: none;
    border: 0;
    color: var(--text-3);
    cursor: pointer;
  }
  .wml-remove:hover { color: var(--danger, #ff6b6b); }
  .wml-toggle:focus-visible, .wml-remove:focus-visible, .wml-add:focus-visible, .wml-seg button:focus-visible {
    outline: 2px solid var(--accent);
    outline-offset: 1px;
  }
  .wml-body { display: flex; flex-direction: column; gap: 7px; padding: 2px 8px 9px; }
  .wml-seg { display: grid; grid-template-columns: 1fr 1fr; gap: 4px; }
  .wml-seg button {
    height: 26px;
    background: var(--bg-2);
    border: 1px solid var(--border);
    border-radius: var(--r-sm, 4px);
    color: var(--text-2);
    font-size: var(--fs-xs);
    cursor: pointer;
  }
  .wml-seg button.on {
    color: var(--text-1);
    border-color: var(--accent);
    box-shadow: inset 0 0 0 1px var(--accent);
  }
  .wml-seg button:disabled { opacity: 0.45; cursor: not-allowed; }
  .wml-text {
    width: 100%;
    box-sizing: border-box;
    padding: 5px 7px;
    font-size: var(--fs-xs);
  }
  .wml-slider {
    display: flex;
    align-items: center;
    gap: 8px;
    font-size: var(--fs-xs);
    color: var(--text-3);
  }
  .wml-slider > span:first-child { min-width: 58px; white-space: nowrap; }
  .wml-slider input[type='range'] { flex: 1; min-width: 0; accent-color: var(--accent); }
  .wml-val { min-width: 34px; text-align: right; color: var(--text-2); }
  .wml-well { width: 34px; height: 22px; padding: 0; border: 1px solid var(--border); background: none; cursor: pointer; }
  .wml-add {
    display: flex;
    align-items: center;
    justify-content: center;
    gap: 6px;
    height: 28px;
    background: var(--bg-2);
    border: 1px dashed var(--border);
    border-radius: var(--r-sm, 4px);
    color: var(--text-2);
    font-size: var(--fs-xs);
    cursor: pointer;
  }
  .wml-add:hover:not(:disabled) { color: var(--text-1); border-color: var(--accent); }
  .wml-add:disabled { opacity: 0.5; cursor: not-allowed; }
  .wml-hint { margin: 0; font-size: 11px; color: var(--text-3); line-height: 1.4; }
  .wml-hint.warn { display: flex; align-items: center; gap: 5px; color: var(--warn, #f0b429); }
</style>
