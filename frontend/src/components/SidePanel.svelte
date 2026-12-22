<script>
  /**
   * The extension's side panel: the case note, and a tab for each plugin that sits beside
   * a web page (`lib/plugins/beside.svelte.js`). With none, it is the note alone and shows
   * no tab. Mounted in place of the app (`main.js`).
   *
   * The note stays mounted behind a plugin: it holds the extension's messages, and a
   * capture or a quote sent from the page's menu still lands in it. A plugin mounts the
   * first time its tab is shown, so nothing of the page is asked for before that press,
   * and stays as it was when the note comes back. The tab last shown opens again.
   */
  import { onDestroy, onMount, tick, untrack } from 'svelte';
  import { ink } from '../lib/motion/ink.js';
  import { mountBeside, pluginsBeside } from '../lib/plugins/beside.svelte.js';
  import { dropCapture } from '../lib/plugins/page.js';
  import { caseState } from '../lib/state.svelte.js';
  import Icon from './Icon.svelte';
  import NotePanel from './NotePanel.svelte';

  const NOTE = 'note';
  const FRONT_KEY = 'azimut:sidePanel';

  let plugins = $state.raw([]);
  let front = $state(NOTE);
  let note = $state(null);
  // id → the element its plugin fills, and why it did not start
  let places = $state({});
  let failed = $state({});
  const running = new Map();
  let gone = false;

  onMount(async () => {
    const found = await pluginsBeside();
    if (gone) return;
    plugins = found;
    let last = null;
    try { last = localStorage.getItem(FRONT_KEY); } catch { /* this browser keeps nothing */ }
    if (found.some(({ id }) => id === last)) void show(last);
  });
  onDestroy(() => {
    gone = true;
    for (const plugin of running.values()) plugin.stop();
    running.clear();
  });

  async function show(id) {
    front = id;
    // what a plugin was waiting for on the page is given up with its tab
    if (id === NOTE) dropCapture('the note was opened');
    try { localStorage.setItem(FRONT_KEY, id); } catch { /* the tab holds for this visit */ }
    if (id === NOTE || running.has(id)) return;
    await tick();
    const plugin = plugins.find((one) => one.id === id);
    if (gone || !plugin || !places[id] || running.has(id)) return;
    const entry = mountBeside(plugin, places[id]);
    running.set(id, entry);
    entry.ready.catch((error) => {
      console.error(`Plugin ${id} did not start in the panel`, error);
      entry.stop();
      running.delete(id);
      if (!gone) failed = { ...failed, [id]: error?.message || String(error) };
    });
  }

  function retry(id) {
    const { [id]: _, ...others } = failed;
    failed = others;
    void show(id);
  }

  // each plugin hears of another case, or another name for the same
  let known = null;
  $effect(() => {
    const now = `${caseState.current?.id ?? ''}\u0000${caseState.current?.name ?? ''}`;
    untrack(() => {
      const changed = known !== null && known !== now;
      known = now;
      if (changed) for (const plugin of running.values()) plugin.changed();
    });
  });
</script>

<div class="side-panel">
  {#if plugins.length}
    <header class="side-tabs">
      <div class="strip" role="tablist" aria-label="Beside this page" use:ink={'x'}>
        <button type="button" class="side-tab" class:active={front === NOTE} role="tab" aria-selected={front === NOTE}
          title="The case note" onclick={() => show(NOTE)}><Icon name="note" size={15} /><span>Note</span></button>
        {#each plugins as plugin (plugin.id)}
          <button type="button" class="side-tab" class:active={front === plugin.id} role="tab" aria-selected={front === plugin.id}
            title={`${plugin.name}, beside this page`} onclick={() => show(plugin.id)}>
            {#if typeof plugin.module.panelIcon === 'string'}<span class="mark" aria-hidden="true">{@html plugin.module.panelIcon}</span>{:else}<Icon name="plug" size={15} />{/if}
            <span>{plugin.name}</span></button>
        {/each}
        <span class="ink" aria-hidden="true"></span>
      </div>
      <button type="button" class="in-case" title="The case everything goes to" aria-haspopup="menu" onclick={(event) => note?.askCase(event.currentTarget)}>
        <Icon name="folder" size={13} /><span>{caseState.current?.name ?? 'Pick a case'}</span><Icon name="chevronDown" size={11} /></button>
    </header>
  {/if}
  <div class="side-body" class:off={front !== NOTE}>
    <NotePanel bind:this={note} shown={front === NOTE} cased={!plugins.length} />
  </div>
  {#each plugins as plugin (plugin.id)}
    <div class="side-body" class:off={front !== plugin.id} role="tabpanel" aria-label={plugin.name}>
      {#if failed[plugin.id]}
        <div class="failed" role="alert">
          <p>{plugin.name} did not start: {failed[plugin.id]}</p>
          <button type="button" class="btn btn-sm" onclick={() => retry(plugin.id)}>Try again</button>
        </div>
      {/if}
      <div class="plugin-place" bind:this={places[plugin.id]}></div>
    </div>
  {/each}
</div>

<style>
  .side-panel { height: 100%; display: flex; flex-direction: column; min-height: 0; background: var(--bg-1); }
  .side-tabs {
    flex: none; display: flex; align-items: stretch; justify-content: space-between; gap: 8px; min-height: 38px; padding: 0 8px;
    border-bottom: 1px solid var(--border); background: var(--bg-1);
  }
  .strip { position: relative; display: flex; gap: 2px; min-width: 0; }
  .side-tab {
    display: inline-flex; align-items: center; gap: 7px; min-width: 0; padding: 0 12px; border: none; background: none;
    color: var(--text-3); font: inherit; font-size: var(--fs-sm); font-weight: 600; cursor: pointer;
    transition: color var(--motion-hover) var(--ease);
  }
  .side-tab:hover, .side-tab.active { color: var(--text-1); }
  .side-tab:focus-visible { outline: 2px solid var(--accent); outline-offset: -3px; border-radius: var(--r-sm); }
  /* the accent's mark, sliding under the tab shown (lib/motion/ink.js) */
  .ink {
    position: absolute; left: 0; bottom: 0; width: 1px; height: 2px; transform-origin: left; pointer-events: none;
    background: var(--accent); opacity: 0; transition: transform var(--motion-slide) var(--ease-out), opacity var(--motion-hover) var(--ease);
  }
  .ink:global(.ink-instant) { transition: none; }
  .mark { display: inline-flex; width: 16px; height: 16px; }
  .mark :global(svg) { width: 16px; height: 16px; }
  .in-case {
    align-self: center; display: inline-flex; align-items: center; gap: 5px; min-width: 0; padding: 4px 7px; border: none;
    border-radius: var(--r-sm); background: none; color: var(--text-2); font: inherit; font-size: var(--fs-sm); cursor: pointer;
  }
  .in-case:hover { background: var(--bg-3); color: var(--text-1); }
  .in-case span { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .in-case :global(svg) { flex: none; }
  .side-body { flex: 1; min-height: 0; position: relative; animation: motion-fade-in var(--motion-pop) var(--ease) backwards; }
  /* the note keeps its menus and its toasts while a plugin shows: only what it draws is put away (`shown`) */
  .side-body.off { flex: none; height: 0; animation: none; }
  .side-body.off .plugin-place { display: none; }
  .plugin-place { position: absolute; inset: 0; }
  .plugin-place :global(.azimut-plugin-beside) { position: absolute; inset: 0; }
  .failed { position: relative; z-index: 1; display: grid; justify-items: start; gap: 10px; padding: 18px; color: var(--text-2); line-height: 1.5; }
  .failed p { margin: 0; }
</style>
